from __future__ import annotations

import uuid

import pytest

from insureflow_common.auth import undeclared_routes
from insureflow_common.testing import auth_header

from .conftest import profile_payload


def test_every_route_declares_access(app):
    """skill.md §10: deny by default; no undeclared routes."""
    assert undeclared_routes(app) == []


def test_platform_endpoints(client):
    """NFR-09: health, readiness (DB + migrations at head), metrics and OpenAPI."""
    assert client.get("/health/live").status_code == 200
    ready = client.get("/health/ready")
    assert ready.status_code == 200, ready.get_json()
    assert ready.get_json()["checks"]["migrations"]["ok"] is True
    assert client.get("/metrics").status_code == 200
    spec = client.get("/openapi.json")
    assert spec.status_code == 200
    assert "/api/customers/{customer_id}/documents" in spec.get_json()["paths"]


def test_create_profile(client, client_id, client_headers):
    """FR-CUS-01/02: a CLIENT creates their own profile; id = jwt.sub; KYC starts NOT_STARTED."""
    resp = client.post("/api/customers", json=profile_payload(), headers=client_headers)
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["id"] == client_id
    assert body["kyc_status"] == "NOT_STARTED"
    assert body["address"]["pincode"] == "560001" and body["address"]["line2"] is None
    assert isinstance(body["age"], int) and body["age"] >= 18
    assert resp.headers["Location"].endswith(f"/api/customers/{client_id}")


def test_create_profile_twice_is_409(client, client_headers):
    """FR-CUS-01: exactly one profile per CLIENT."""
    client.post("/api/customers", json=profile_payload(), headers=client_headers)
    resp = client.post("/api/customers", json=profile_payload(), headers=client_headers)
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "CUSTOMER_EXISTS"


@pytest.mark.parametrize(
    "overrides",
    [
        {"gender": "M"},
        {"annual_income_band": "LOTS"},
        {"date_of_birth": "2015-01-01"},
        {"phone": "12"},
        {"address": {"line1": "x", "city": "y", "state": "z", "pincode": "0123"}},
        {"unexpected": True},
    ],
)
def test_create_profile_validation(client, client_headers, overrides):
    """FR-CUS-02: invalid input gives 400 VALIDATION_ERROR with details."""
    resp = client.post("/api/customers", json=profile_payload(**overrides), headers=client_headers)
    assert resp.status_code == 400
    err = resp.get_json()["error"]
    assert err["code"] == "VALIDATION_ERROR" and err["details"]


def test_create_requires_token(client):
    assert client.post("/api/customers", json=profile_payload()).status_code == 401


def test_only_clients_create_profiles(client, admin_headers):
    assert client.post("/api/customers", json=profile_payload(), headers=admin_headers).status_code == 403


def test_get_me(client, client_headers, create_profile, client_id):
    """FR-CUS-01: the frontend reads the caller's own profile through /me."""
    resp = client.get("/api/customers/me", headers=client_headers)
    assert resp.status_code == 404 and resp.get_json()["error"]["code"] == "CUSTOMER_NOT_FOUND"
    create_profile(client_id)
    resp = client.get("/api/customers/me", headers=client_headers)
    assert resp.status_code == 200 and resp.get_json()["id"] == client_id


def test_client_cannot_see_other_customer(client, create_profile, client_headers):
    """skill.md §10.4: another customer's profile is 404, not 403 (anti-enumeration)."""
    other = create_profile()
    resp = client.get(f"/api/customers/{other}", headers=client_headers)
    assert resp.status_code == 404 and resp.get_json()["error"]["code"] == "CUSTOMER_NOT_FOUND"
    assert client.patch(f"/api/customers/{other}", json={"smoker": True}, headers=client_headers).status_code == 404


def test_agent_access_only_when_assigned(app, client, create_profile):
    """FR-CUS-09: an AGENT sees a customer only when assigned."""
    from app.extensions import db
    from app.models import Customer

    agent_id = uuid.uuid4()
    cid = create_profile()
    agent = auth_header(str(agent_id), "AGENT")
    assert client.get(f"/api/customers/{cid}", headers=agent).status_code == 404
    with app.app_context():
        db.session.get(Customer, uuid.UUID(cid)).assigned_agent_id = agent_id
        db.session.commit()
    assert client.get(f"/api/customers/{cid}", headers=agent).status_code == 200
    resp = client.patch(f"/api/customers/{cid}", json={"occupation": "Teacher"}, headers=agent)
    assert resp.status_code == 200 and resp.get_json()["occupation"] == "Teacher"


def test_admin_reads_any_profile(client, create_profile, admin_headers):
    cid = create_profile()
    assert client.get(f"/api/customers/{cid}", headers=admin_headers).status_code == 200
    assert client.get(f"/api/customers/{uuid.uuid4()}", headers=admin_headers).status_code == 404


def test_patch_partial_update(client, create_profile, client_id, client_headers):
    """FR-CUS-10: PATCH changes only the supplied fields, including part of the address."""
    create_profile(client_id)
    resp = client.patch(
        f"/api/customers/{client_id}",
        json={"smoker": True, "address": {"city": "Mysuru"}},
        headers=client_headers,
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["smoker"] is True and body["full_name"] == "Asha Rao"
    assert body["address"]["city"] == "Mysuru" and body["address"]["line1"] == "12 MG Road"


def test_patch_rejects_bad_values(client, create_profile, client_id, client_headers):
    create_profile(client_id)
    resp = client.patch(f"/api/customers/{client_id}", json={"date_of_birth": "2020-01-01"}, headers=client_headers)
    assert resp.status_code == 400
    assert resp.get_json()["error"]["details"][0]["field"] == "date_of_birth"
    resp = client.patch(f"/api/customers/{client_id}", json={"kyc_status": "VERIFIED"}, headers=client_headers)
    assert resp.status_code == 400  # clients cannot set KYC status themselves


def test_put_replaces_profile(client, create_profile, client_id, client_headers):
    """FR-CUS-02: PUT replaces all editable fields."""
    create_profile(client_id)
    body = profile_payload(full_name="Asha R", occupation=None, gender="OTHER")
    resp = client.put(f"/api/customers/{client_id}", json=body, headers=client_headers)
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["full_name"] == "Asha R" and data["occupation"] is None and data["gender"] == "OTHER"
    partial = {"full_name": "Only Name"}
    assert client.put(f"/api/customers/{client_id}", json=partial, headers=client_headers).status_code == 400


def test_list_customers_admin_filters(client, create_profile, admin_headers):
    """FR-CUS-08: ADMIN lists and searches customers with filters and pagination."""
    create_profile(full_name="Ravi Kumar", email="ravi@example.com")
    create_profile(full_name="Meera Iyer", email="meera@example.com")
    resp = client.get("/api/customers?q=ravi&per_page=5", headers=admin_headers)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["total"] == 1 and body["items"][0]["full_name"] == "Ravi Kumar" and body["per_page"] == 5
    assert client.get("/api/customers?kyc_status=NOT_STARTED", headers=admin_headers).get_json()["total"] == 2
    assert client.get("/api/customers?kyc_status=VERIFIED", headers=admin_headers).get_json()["total"] == 0
    resp = client.get("/api/customers?created_from=2000-01-01&created_to=2999-12-31", headers=admin_headers)
    assert resp.get_json()["total"] == 2


def test_list_customers_bad_query(client, admin_headers):
    assert client.get("/api/customers?kyc_status=DONE", headers=admin_headers).status_code == 400
    assert client.get("/api/customers?per_page=1000", headers=admin_headers).status_code == 400


def test_list_customers_agent_sees_assigned_only(app, client, create_profile):
    """FR-CUS-09: an AGENT can list only their assigned customers."""
    from app.extensions import db
    from app.models import Customer

    agent_id = uuid.uuid4()
    mine = create_profile()
    create_profile()
    with app.app_context():
        db.session.get(Customer, uuid.UUID(mine)).assigned_agent_id = agent_id
        db.session.commit()
    body = client.get("/api/customers", headers=auth_header(str(agent_id), "AGENT")).get_json()
    assert body["total"] == 1 and body["items"][0]["id"] == mine


def test_clients_cannot_list(client, client_headers):
    """FR-CUS-08: listing is ADMIN/AGENT only."""
    assert client.get("/api/customers", headers=client_headers).status_code == 403
    assert client.get("/api/customers").status_code == 401
