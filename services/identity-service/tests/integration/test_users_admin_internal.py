from __future__ import annotations

import uuid

from insureflow_common.auth import undeclared_routes
from insureflow_common.testing import auth_header

from .conftest import PASSWORD


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_every_route_declares_access(app):
    """skill.md §10: deny by default; no undeclared routes."""
    assert undeclared_routes(app) == []


def test_client_cannot_list_users(register, login, client):
    """FR-ID-07: RBAC - 403 for non-admins."""
    register()
    token = login().get_json()["access_token"]
    assert client.get("/api/users", headers=_bearer(token)).status_code == 403


def test_admin_lists_and_filters_users(admin_token, register, client):
    register()
    resp = client.get("/api/users?role=CLIENT&per_page=10", headers=_bearer(admin_token))
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["total"] == 1 and body["items"][0]["role"] == "CLIENT"


def test_admin_list_rejects_bad_query(admin_token, client):
    resp = client.get("/api/users?per_page=1000", headers=_bearer(admin_token))
    assert resp.status_code == 400


def test_admin_creates_agent(admin_token, client):
    """FR-ID-07: only admins create AGENT accounts."""
    resp = client.post(
        "/api/users",
        json={"email": "agent@example.com", "password": PASSWORD, "full_name": "Agent Smith", "role": "AGENT"},
        headers=_bearer(admin_token),
    )
    assert resp.status_code == 201 and resp.get_json()["role"] == "AGENT"


def test_deactivated_user_cannot_login(admin_token, register, login, client):
    """FR-ID-08."""
    user_id = register().get_json()["id"]
    resp = client.patch(f"/api/users/{user_id}", json={"is_active": False}, headers=_bearer(admin_token))
    assert resp.status_code == 200 and resp.get_json()["is_active"] is False
    resp = login()
    assert resp.status_code == 401 and resp.get_json()["error"]["code"] == "ACCOUNT_DISABLED"


def test_admin_cannot_deactivate_self(app, admin_token, client):
    me = client.get("/api/auth/me", headers=_bearer(admin_token)).get_json()
    resp = client.patch(f"/api/users/{me['id']}", json={"is_active": False}, headers=_bearer(admin_token))
    assert resp.status_code == 409


def test_unknown_user_is_404(admin_token, client):
    resp = client.get(f"/api/users/{uuid.uuid4()}", headers=_bearer(admin_token))
    assert resp.status_code == 404 and resp.get_json()["error"]["code"] == "USER_NOT_FOUND"


def test_admin_stats_and_audit(admin_token, register, login, client):
    """FR-ADM-01/02."""
    register()
    login(password="Wrong-Password-1")
    stats = client.get("/api/admin/identity/stats", headers=_bearer(admin_token)).get_json()
    assert stats["by_role"]["CLIENT"] == 1 and stats["by_role"]["ADMIN"] == 1
    audit = client.get("/api/admin/identity/audit?action=LOGIN_FAILED", headers=_bearer(admin_token)).get_json()
    assert audit["total"] >= 1


def test_audit_log_is_append_only(app):
    """NFR-17: UPDATE on audit_log is refused by the database."""
    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    from app.extensions import db

    with app.app_context():
        db.session.execute(
            text(
                "INSERT INTO audit_log (id, action, resource_type, outcome, details) "
                "VALUES (gen_random_uuid(), 'X', 'test', 'SUCCESS', '{}')"
            )
        )
        db.session.commit()
        with pytest.raises(DBAPIError):
            db.session.execute(text("UPDATE audit_log SET action = 'Y'"))
            db.session.commit()
        db.session.rollback()


def test_service_token_issued_for_valid_client(client):
    """FR-ID-11."""
    resp = client.post(
        "/internal/auth/token", json={"client_id": "policy-service", "client_secret": "test-secret-policy"}
    )
    assert resp.status_code == 200
    token = resp.get_json()["access_token"]
    # The service token works on /internal and is refused on user endpoints.
    assert client.get("/api/auth/me", headers=_bearer(token)).status_code == 403


def test_service_token_denied_for_bad_secret(client):
    resp = client.post("/internal/auth/token", json={"client_id": "policy-service", "client_secret": "nope"})
    assert resp.status_code == 401 and resp.get_json()["error"]["code"] == "INVALID_CLIENT"


def test_internal_user_lookup_requires_service_token(register, login, client):
    """ADR-09: user tokens are rejected on /internal."""
    user = register().get_json()
    user_token = login().get_json()["access_token"]
    assert client.get(f"/internal/users/{user['id']}", headers=_bearer(user_token)).status_code == 403
    resp = client.get(f"/internal/users/{user['id']}", headers=auth_header("claims-service", "SERVICE"))
    assert resp.status_code == 200 and resp.get_json()["email"] == "asha@example.com"


def test_health_endpoints(client):
    assert client.get("/health/live").status_code == 200
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.get_json()["checks"]["migrations"]["ok"] is True
