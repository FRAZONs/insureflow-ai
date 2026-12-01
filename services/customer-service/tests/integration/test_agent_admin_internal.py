from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

import responses
from sqlalchemy import text

from insureflow_common.testing import auth_header

from ..conftest import IDENTITY_URL


def _identity_user(user_id, role="AGENT", is_active=True):
    return {
        "id": str(user_id),
        "email": "agent@example.com",
        "full_name": "Agent A",
        "phone": None,
        "role": role,
        "is_active": is_active,
    }


@responses.activate
def test_assign_agent(client, create_profile, admin_headers):
    """FR-CUS-09: ADMIN assigns an active AGENT (checked with identity); then the agent can see the customer."""
    agent_id = uuid.uuid4()
    responses.get(f"{IDENTITY_URL}/internal/users/{agent_id}", json=_identity_user(agent_id))
    cid = create_profile()
    resp = client.put(f"/api/customers/{cid}/agent", json={"agent_id": str(agent_id)}, headers=admin_headers)
    assert resp.status_code == 200 and resp.get_json()["assigned_agent_id"] == str(agent_id)
    assert client.get(f"/api/customers/{cid}", headers=auth_header(str(agent_id), "AGENT")).status_code == 200
    resp = client.put(f"/api/customers/{cid}/agent", json={"agent_id": None}, headers=admin_headers)
    assert resp.status_code == 200 and resp.get_json()["assigned_agent_id"] is None


@responses.activate
def test_assign_agent_rejects_non_agents(client, create_profile, admin_headers):
    """FR-CUS-09: the assignee must be an active AGENT (422 INVALID_AGENT)."""
    cid = create_profile()
    client_user, missing, inactive = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    responses.get(f"{IDENTITY_URL}/internal/users/{client_user}", json=_identity_user(client_user, role="CLIENT"))
    responses.get(f"{IDENTITY_URL}/internal/users/{missing}", status=404, json={"error": {}})
    responses.get(f"{IDENTITY_URL}/internal/users/{inactive}", json=_identity_user(inactive, is_active=False))
    for agent_id in (client_user, missing, inactive):
        resp = client.put(f"/api/customers/{cid}/agent", json={"agent_id": str(agent_id)}, headers=admin_headers)
        assert resp.status_code == 422 and resp.get_json()["error"]["code"] == "INVALID_AGENT"


@responses.activate
def test_assign_agent_identity_down(client, create_profile, admin_headers):
    """NFR-05: identity unavailable gives 503 with Retry-After."""
    agent_id = uuid.uuid4()
    responses.get(f"{IDENTITY_URL}/internal/users/{agent_id}", status=503)
    cid = create_profile()
    resp = client.put(f"/api/customers/{cid}/agent", json={"agent_id": str(agent_id)}, headers=admin_headers)
    assert resp.status_code == 503 and "Retry-After" in resp.headers


def test_assign_agent_access_and_validation(client, create_profile, client_headers, admin_headers):
    cid = create_profile()
    url = f"/api/customers/{cid}/agent"
    assert client.put(url, json={"agent_id": str(uuid.uuid4())}, headers=client_headers).status_code == 403
    assert client.put(url, json={"agent_id": "nope"}, headers=admin_headers).status_code == 400
    missing = f"/api/customers/{uuid.uuid4()}/agent"
    assert client.put(missing, json={"agent_id": None}, headers=admin_headers).status_code == 404


def test_internal_summary(client, create_profile):
    """CONTRACTS.md §3: internal summary shape, with computed age; SERVICE token only."""
    cid = create_profile(date_of_birth="1990-05-17", smoker=True)
    service = auth_header("policy-service", "SERVICE")
    resp = client.get(f"/internal/customers/{cid}/summary", headers=service)
    assert resp.status_code == 200
    body = resp.get_json()
    assert set(body) == {
        "id",
        "full_name",
        "email",
        "kyc_status",
        "date_of_birth",
        "age",
        "gender",
        "smoker",
        "annual_income_band",
        "occupation",
        "assigned_agent_id",
    }
    today = datetime.now(UTC).date()
    dob = date(1990, 5, 17)
    expected_age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    assert body["age"] == expected_age and body["smoker"] is True and body["assigned_agent_id"] is None
    assert body["kyc_status"] == "NOT_STARTED" and body["date_of_birth"] == "1990-05-17"
    assert client.get(f"/internal/customers/{uuid.uuid4()}/summary", headers=service).status_code == 404


def test_internal_summary_rejects_user_tokens(client, create_profile, admin_headers):
    """skill.md §10.5: user tokens are rejected on /internal/*."""
    cid = create_profile()
    assert client.get(f"/internal/customers/{cid}/summary", headers=admin_headers).status_code == 403
    assert client.get(f"/internal/customers/{cid}/summary").status_code == 401


def test_service_token_rejected_on_public_api(client, create_profile):
    cid = create_profile()
    service = auth_header("policy-service", "SERVICE")
    assert client.get(f"/api/customers/{cid}", headers=service).status_code == 403


def test_admin_stats(client, create_profile, admin_headers, upload):
    """FR-ADM-01: counts by KYC status, total, new in the last 30 days."""
    first = create_profile()
    create_profile()
    upload(first, auth_header(first, "CLIENT"))
    resp = client.get("/api/admin/customers/stats", headers=admin_headers)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["customers_total"] == 2 and body["new_last_30_days"] == 2 and body["unassigned"] == 2
    assert body["by_kyc_status"] == {"NOT_STARTED": 1, "PENDING": 1, "VERIFIED": 0, "REJECTED": 0}


def test_admin_audit_and_access(client, create_profile, client_headers, admin_headers):
    """FR-ADM-02: audit page; ADMIN only."""
    cid = create_profile()
    resp = client.get(f"/api/admin/customers/audit?resource_id={cid}", headers=admin_headers)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["total"] == 1 and body["items"][0]["action"] == "CUSTOMER_CREATED"
    assert body["items"][0]["actor_id"] == cid
    assert client.get("/api/admin/customers/audit", headers=client_headers).status_code == 403
    assert client.get("/api/admin/customers/stats", headers=client_headers).status_code == 403
    assert client.get("/api/admin/customers/stats").status_code == 401


def test_audit_log_is_append_only(app, create_profile):
    """NFR-17: audit rows cannot be updated or deleted."""
    import pytest
    from sqlalchemy.exc import DBAPIError

    from app.extensions import db

    create_profile()
    with app.app_context(), pytest.raises(DBAPIError):
        db.session.execute(text("DELETE FROM audit_log"))
        db.session.commit()
