from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.extensions import db
from insureflow_common.testing import auth_header

SERVICE = auth_header("policy-service", "SERVICE")

CONTRACT_KEYS = {
    "id",
    "customer_id",
    "product_code",
    "product_line",
    "sum_insured",
    "term_years",
    "premium",
    "breakdown",
    "decision",
    "decision_reasons",
    "status",
    "valid_until",
    "risk_inputs",
    "rule_version",
}


def test_internal_get_matches_contract(client, make_quote):
    """docs/CONTRACTS.md §3: exact internal quote shape."""
    quote = make_quote()
    resp = client.get(f"/internal/quotes/{quote['id']}", headers=SERVICE)
    assert resp.status_code == 200
    body = resp.get_json()
    assert set(body) == CONTRACT_KEYS
    assert body["premium"] == {"amount": 750000, "currency": "INR"}
    assert body["valid_until"].endswith("Z")
    assert client.get(f"/internal/quotes/{uuid.uuid4()}", headers=SERVICE).status_code == 404


def test_internal_rejects_user_tokens(client, make_quote, client_headers):
    """ADR-09: user tokens are rejected on /internal."""
    quote = make_quote()
    assert client.get(f"/internal/quotes/{quote['id']}", headers=client_headers).status_code == 403
    assert client.get(f"/internal/quotes/{quote['id']}").status_code == 401


def test_user_routes_reject_service_tokens(client, make_quote):
    quote = make_quote()
    assert client.get(f"/api/quotes/{quote['id']}", headers=SERVICE).status_code == 403


def test_convert_requires_accepted(client, make_quote):
    """FR-POL-03: only an ACCEPTED quote can be converted (409 otherwise)."""
    quote = make_quote()
    resp = client.post(
        f"/internal/quotes/{quote['id']}/convert", json={"policy_id": str(uuid.uuid4())}, headers=SERVICE
    )
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "QUOTE_NOT_ACCEPTED"


def test_convert_is_idempotent_for_same_policy(client, make_quote, client_headers):
    """FR-POL-03: convert ACCEPTED -> CONVERTED; same policy_id replays 200; other policy 409."""
    quote = make_quote()
    client.post(f"/api/quotes/{quote['id']}/accept", headers=client_headers)
    policy_id = str(uuid.uuid4())
    url = f"/internal/quotes/{quote['id']}/convert"
    first = client.post(url, json={"policy_id": policy_id}, headers=SERVICE)
    assert first.status_code == 200 and first.get_json()["status"] == "CONVERTED"
    again = client.post(url, json={"policy_id": policy_id}, headers=SERVICE)
    assert again.status_code == 200 and again.get_json() == first.get_json()
    other = client.post(url, json={"policy_id": str(uuid.uuid4())}, headers=SERVICE)
    assert other.status_code == 409 and other.get_json()["error"]["code"] == "QUOTE_ALREADY_CONVERTED"
    assert client.post(url, json={"policy_id": "nope"}, headers=SERVICE).status_code == 400
    mine = client.get(f"/api/quotes/{quote['id']}", headers=client_headers).get_json()
    assert mine["policy_id"] == policy_id


def test_admin_stats_and_audit(client, make_quote, client_headers, admin_headers):
    """FR-ADM-01/02: quote KPIs and audit trail."""
    first = make_quote()
    make_quote(age=70)
    client.post(f"/api/quotes/{first['id']}/accept", headers=client_headers)
    client.post(f"/internal/quotes/{first['id']}/convert", json={"policy_id": str(uuid.uuid4())}, headers=SERVICE)
    stats = client.get("/api/admin/quotes/stats", headers=admin_headers).get_json()
    assert stats["quotes_total"] == 2
    assert stats["by_status"]["CONVERTED"] == 1 and stats["by_status"]["OPEN"] == 1
    assert stats["by_decision"] == {"ELIGIBLE": 1, "REFER": 0, "DECLINE": 1}
    assert stats["conversion_rate"] == 0.5
    audit = client.get("/api/admin/quotes/audit?action=QUOTE_CREATED", headers=admin_headers).get_json()
    assert audit["total"] == 2
    by_id = client.get(f"/api/admin/quotes/audit?resource_id={first['id']}", headers=admin_headers).get_json()
    assert {row["action"] for row in by_id["items"]} == {"QUOTE_CREATED", "QUOTE_ACCEPTED", "QUOTE_CONVERTED"}
    assert client.get("/api/admin/quotes/stats", headers=client_headers).status_code == 403


def test_admin_stats_empty(client, admin_headers):
    stats = client.get("/api/admin/quotes/stats", headers=admin_headers).get_json()
    assert stats["quotes_total"] == 0 and stats["conversion_rate"] == 0.0


def test_audit_log_is_append_only(app):
    """NFR-17: UPDATE on audit_log is refused by the database."""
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


def test_health_endpoints(client):
    assert client.get("/health/live").status_code == 200
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.get_json()["checks"]["migrations"]["ok"] is True
