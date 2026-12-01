from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
import requests
import responses
from sqlalchemy import select, update

from app.extensions import db
from app.models import OutboxEvent, Policy
from app.services import policies_service
from insureflow_common.errors import Conflict

from ..conftest import CUSTOMER_URL, QUOTE_URL
from .conftest import (
    AGENT_ID,
    CLIENT_ID,
    OTHER_CLIENT_ID,
    admin_headers,
    agent_headers,
    client_headers,
    make_quote,
    make_summary,
    mock_convert,
    mock_quote,
    mock_summary,
    service_headers,
)


def _apply(client, quote_id, headers=None):
    return client.post("/api/policies", json={"quote_id": quote_id}, headers=headers or client_headers())


def _happy_peers(peers, **quote_kwargs):
    quote = make_quote(**quote_kwargs)
    mock_quote(peers, quote)
    mock_summary(peers, make_summary(customer_id=quote["customer_id"]), customer_id=quote["customer_id"])
    mock_convert(peers, quote["id"])
    return quote


def _count_policies(client):
    return client.get("/api/policies", headers=admin_headers()).get_json()["total"]


# --------------------------------------------------------------------------- create


def test_create_policy_eligible_goes_to_pending_payment(client, peers):
    """FR-POL-03/05: ELIGIBLE quote -> PENDING_PAYMENT; premium/SI/term copied from the quote."""
    quote = _happy_peers(peers)
    resp = _apply(client, quote["id"])
    assert resp.status_code == 201, resp.get_json()
    body = resp.get_json()
    assert body["status"] == "PENDING_PAYMENT"
    assert body["premium"] == quote["premium"] and body["sum_insured"] == quote["sum_insured"]
    assert body["amount_due"] == quote["premium"]
    assert body["term_years"] == 1 and body["product_code"] == "HEALTH_SILVER" and body["product_line"] == "HEALTH"
    assert body["customer_id"] == CLIENT_ID and body["quote_id"] == quote["id"]
    assert body["policy_number"] is None and body["version"] == 1
    assert resp.headers["Location"].endswith(body["id"])
    convert_call = next(c for c in peers.calls if c.request.url.endswith("/convert"))
    assert body["id"].encode() in convert_call.request.body
    assert convert_call.request.headers["Authorization"] == "Bearer test-service-token"


def test_create_policy_refer_goes_to_pending_review(client, peers):
    """FR-POL-05: REFER -> PENDING_REVIEW."""
    quote = _happy_peers(peers, decision="REFER")
    resp = _apply(client, quote["id"])
    assert resp.status_code == 201 and resp.get_json()["status"] == "PENDING_REVIEW"
    assert resp.get_json()["amount_due"]["amount"] == 0


def test_create_policy_declined_quote_is_422(client, peers):
    """FR-POL-05: DECLINE cannot be sold."""
    quote = _happy_peers(peers, decision="DECLINE")
    resp = _apply(client, quote["id"])
    assert resp.status_code == 422 and resp.get_json()["error"]["code"] == "QUOTE_DECLINED"


def test_create_policy_requires_verified_kyc(client, peers):
    """FR-POL-06: 422 KYC_NOT_VERIFIED, and no policy is created."""
    quote = make_quote()
    mock_quote(peers, quote)
    mock_summary(peers, make_summary(kyc_status="PENDING"))
    resp = _apply(client, quote["id"])
    assert resp.status_code == 422 and resp.get_json()["error"]["code"] == "KYC_NOT_VERIFIED"
    assert _count_policies(client) == 0


def test_create_policy_without_profile_is_kyc_not_verified(client, peers):
    """FR-POL-06: no customer profile means KYC is not verified."""
    quote = make_quote()
    mock_quote(peers, quote)
    mock_summary(peers, None)
    resp = _apply(client, quote["id"])
    assert resp.status_code == 422 and resp.get_json()["error"]["code"] == "KYC_NOT_VERIFIED"


def test_create_policy_unknown_quote_is_404(client, peers):
    """FR-POL-03."""
    quote_id = str(uuid.uuid4())
    peers.add(responses.GET, f"{QUOTE_URL}/internal/quotes/{quote_id}", json={}, status=404)
    resp = _apply(client, quote_id)
    assert resp.status_code == 404 and resp.get_json()["error"]["code"] == "QUOTE_NOT_FOUND"


def test_create_policy_other_customers_quote_is_404(client, peers):
    """FR-POL-11 / skill.md §10.4: another customer's quote is indistinguishable from a missing one."""
    quote = make_quote(customer_id=OTHER_CLIENT_ID)
    mock_quote(peers, quote)
    resp = _apply(client, quote["id"])
    assert resp.status_code == 404 and resp.get_json()["error"]["code"] == "QUOTE_NOT_FOUND"


def test_create_policy_quote_not_accepted_is_409(client, peers):
    """FR-POL-03: only accepted quotes."""
    quote = make_quote(status="OPEN")
    mock_quote(peers, quote)
    mock_summary(peers, make_summary())
    resp = _apply(client, quote["id"])
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "QUOTE_NOT_ACCEPTED"


def test_create_policy_expired_quote_is_409(client, peers):
    """FR-POL-03: only unexpired quotes."""
    quote = make_quote(valid_until=datetime.now(UTC) - timedelta(minutes=1))
    mock_quote(peers, quote)
    mock_summary(peers, make_summary())
    resp = _apply(client, quote["id"])
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "QUOTE_EXPIRED"


def test_create_policy_inactive_product_is_422(client, peers):
    """FR-POL-02: a deactivated product cannot be sold."""
    client.patch("/api/products/HEALTH_SILVER", json={"is_active": False}, headers=admin_headers())
    quote = _happy_peers(peers)
    resp = _apply(client, quote["id"])
    assert resp.status_code == 422 and resp.get_json()["error"]["code"] == "PRODUCT_INACTIVE"


def test_create_policy_unknown_product_is_422(client, peers):
    quote = _happy_peers(peers, product_code="PET_BASIC")
    resp = _apply(client, quote["id"])
    assert resp.status_code == 422 and resp.get_json()["error"]["code"] == "PRODUCT_NOT_FOUND"


def test_quote_service_down_is_503(client, peers):
    """ARCHITECTURE §4.1: quote-service down -> 503 DEPENDENCY_UNAVAILABLE with Retry-After."""
    quote_id = str(uuid.uuid4())
    peers.add(responses.GET, f"{QUOTE_URL}/internal/quotes/{quote_id}", body=requests.ConnectionError("refused"))
    resp = _apply(client, quote_id)
    assert resp.status_code == 503 and resp.get_json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert resp.headers["Retry-After"]


def test_quote_service_500_is_503(client, peers):
    quote_id = str(uuid.uuid4())
    peers.add(responses.GET, f"{QUOTE_URL}/internal/quotes/{quote_id}", json={}, status=500)
    assert _apply(client, quote_id).status_code == 503


def test_customer_service_down_fails_closed(client, peers):
    """FR-POL-06 / ARCHITECTURE §4.1: never skip KYC; customer-service down -> 503 and no policy."""
    quote = make_quote()
    mock_quote(peers, quote)
    peers.add(
        responses.GET,
        f"{CUSTOMER_URL}/internal/customers/{CLIENT_ID}/summary",
        body=requests.ConnectionError("down"),
    )
    resp = _apply(client, quote["id"])
    assert resp.status_code == 503 and resp.get_json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert _count_policies(client) == 0


def test_convert_conflict_rolls_back(client, peers):
    """FR-POL-03: no partial policy when the quote cannot be converted."""
    quote = make_quote()
    mock_quote(peers, quote)
    mock_summary(peers, make_summary())
    mock_convert(peers, quote["id"], status=409)
    resp = _apply(client, quote["id"])
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "QUOTE_NOT_ACCEPTED"
    assert _count_policies(client) == 0


def test_convert_down_rolls_back(client, peers):
    quote = make_quote()
    mock_quote(peers, quote)
    mock_summary(peers, make_summary())
    peers.add(responses.POST, f"{QUOTE_URL}/internal/quotes/{quote['id']}/convert", body=requests.ConnectionError("x"))
    assert _apply(client, quote["id"]).status_code == 503
    assert _count_policies(client) == 0


def test_second_application_for_same_quote_is_409(client, peers):
    quote = _happy_peers(peers)
    assert _apply(client, quote["id"]).status_code == 201
    resp = _apply(client, quote["id"])
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "POLICY_ALREADY_EXISTS"


def test_create_policy_validation_and_auth(client):
    assert client.post("/api/policies", json={"quote_id": "nope"}, headers=client_headers()).status_code == 400
    assert client.post("/api/policies", json={}, headers=client_headers()).status_code == 400
    assert client.post("/api/policies", json={"quote_id": str(uuid.uuid4())}).status_code == 401
    resp = client.post("/api/policies", json={"quote_id": str(uuid.uuid4())}, headers=admin_headers())
    assert resp.status_code == 403


def test_agent_applies_for_assigned_customer(client, peers):
    """skill.md §10.4: AGENT acts for assigned customers only."""
    quote = make_quote()
    mock_quote(peers, quote)
    mock_summary(peers, make_summary(assigned_agent_id=AGENT_ID))
    mock_convert(peers, quote["id"])
    resp = _apply(client, quote["id"], headers=agent_headers())
    assert resp.status_code == 201 and resp.get_json()["customer_id"] == CLIENT_ID


def test_agent_cannot_apply_for_unassigned_customer(client, peers):
    quote = make_quote()
    mock_quote(peers, quote)
    mock_summary(peers, make_summary(assigned_agent_id=str(uuid.uuid4())))
    assert _apply(client, quote["id"], headers=agent_headers()).status_code == 404


# --------------------------------------------------------------------------- read


def test_client_sees_only_own_policies(client, make_policy):
    """FR-POL-11: a client sees only their own policies; others are 404."""
    own = make_policy()
    other = make_policy(customer_id=OTHER_CLIENT_ID)
    body = client.get("/api/policies", headers=client_headers()).get_json()
    assert [p["id"] for p in body["items"]] == [own]
    assert client.get(f"/api/policies/{own}", headers=client_headers()).status_code == 200
    resp = client.get(f"/api/policies/{other}", headers=client_headers())
    assert resp.status_code == 404 and resp.get_json()["error"]["code"] == "POLICY_NOT_FOUND"


def test_client_cannot_widen_list_with_customer_id(client, make_policy):
    """FR-POL-11."""
    make_policy(customer_id=OTHER_CLIENT_ID)
    body = client.get(f"/api/policies?customer_id={OTHER_CLIENT_ID}", headers=client_headers()).get_json()
    assert body["total"] == 0


def test_admin_sees_all_and_filters(client, make_policy):
    """FR-POL-11: filters status and line."""
    make_policy()
    make_policy(status="ACTIVE", customer_id=OTHER_CLIENT_ID)
    assert client.get("/api/policies", headers=admin_headers()).get_json()["total"] == 2
    assert client.get("/api/policies?status=ACTIVE", headers=admin_headers()).get_json()["total"] == 1
    assert client.get("/api/policies?line=LIFE", headers=admin_headers()).get_json()["total"] == 0
    filtered = client.get(f"/api/policies?customer_id={OTHER_CLIENT_ID}", headers=admin_headers()).get_json()
    assert filtered["total"] == 1
    assert client.get("/api/policies?status=BOGUS", headers=admin_headers()).status_code == 400


def test_policies_require_auth(client):
    assert client.get("/api/policies").status_code == 401
    assert client.get(f"/api/policies/{uuid.uuid4()}", headers=admin_headers()).status_code == 404


def test_agent_reads_assigned_customer_policies(client, peers, make_policy):
    """skill.md §10.4: AGENT allowed for assigned customers (assignment cached)."""
    policy_id = make_policy()
    mock_summary(peers, make_summary(assigned_agent_id=AGENT_ID))
    assert client.get(f"/api/policies/{policy_id}", headers=agent_headers()).status_code == 200
    body = client.get(f"/api/policies?customer_id={CLIENT_ID}", headers=agent_headers()).get_json()
    assert body["total"] == 1
    summary_calls = [c for c in peers.calls if "/summary" in c.request.url]
    assert len(summary_calls) == 1  # second check served from the 60 s cache


def test_agent_denied_for_unassigned_customer(client, peers, make_policy):
    policy_id = make_policy()
    mock_summary(peers, make_summary(assigned_agent_id=None))
    assert client.get(f"/api/policies/{policy_id}", headers=agent_headers()).status_code == 404
    assert client.get(f"/api/policies?customer_id={CLIENT_ID}", headers=agent_headers()).status_code == 403


def test_agent_list_requires_customer_filter(client):
    resp = client.get("/api/policies", headers=agent_headers())
    assert resp.status_code == 422 and resp.get_json()["error"]["code"] == "CUSTOMER_ID_REQUIRED"


# --------------------------------------------------------------------------- admin review


def test_admin_approves_referred_policy(client, make_policy):
    """FR-POL-04/05: PENDING_REVIEW -> PENDING_PAYMENT on APPROVE."""
    policy_id = make_policy(status="PENDING_REVIEW")
    resp = client.put(f"/api/policies/{policy_id}", json={"decision": "APPROVE"}, headers=admin_headers())
    assert resp.status_code == 200 and resp.get_json()["status"] == "PENDING_PAYMENT"
    assert resp.get_json()["version"] == 2


def test_admin_rejects_referred_policy(client, make_policy):
    """FR-POL-04: PENDING_REVIEW -> REJECTED."""
    policy_id = make_policy(status="PENDING_REVIEW")
    resp = client.put(
        f"/api/policies/{policy_id}", json={"decision": "REJECT", "reason": "High risk"}, headers=admin_headers()
    )
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "REJECTED" and resp.get_json()["review_reason"] == "High risk"
    audit = client.get(f"/api/admin/policies/audit?resource_id={policy_id}", headers=admin_headers()).get_json()
    assert audit["items"][0]["action"] == "POLICY_REJECTED"


def test_review_outside_pending_review_is_409(client, make_policy):
    """FR-POL-04: invalid transition -> 409 INVALID_TRANSITION."""
    policy_id = make_policy(status="ACTIVE")
    resp = client.put(f"/api/policies/{policy_id}", json={"decision": "APPROVE"}, headers=admin_headers())
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "INVALID_TRANSITION"


def test_review_requires_admin_and_valid_body(client, make_policy):
    policy_id = make_policy(status="PENDING_REVIEW")
    url = f"/api/policies/{policy_id}"
    assert client.put(url, json={"decision": "APPROVE"}, headers=client_headers()).status_code == 403
    assert client.put(url, json={"decision": "MAYBE"}, headers=admin_headers()).status_code == 400
    resp = client.put(f"/api/policies/{uuid.uuid4()}", json={"decision": "APPROVE"}, headers=admin_headers())
    assert resp.status_code == 404


# --------------------------------------------------------------------------- cancel


def test_client_cancels_pending_payment_policy(app, client, make_policy):
    """FR-POL-08: cancel with reason; policy.cancelled written to the outbox."""
    policy_id = make_policy()
    resp = client.post(
        f"/api/policies/{policy_id}/cancel", json={"reason": "Changed my mind"}, headers=client_headers()
    )
    assert resp.status_code == 200 and resp.get_json()["status"] == "CANCELLED"
    assert resp.get_json()["cancellation_reason"] == "Changed my mind"
    with app.app_context():
        events = db.session.execute(select(OutboxEvent)).scalars().all()
        assert [e.event_type for e in events] == ["policy.cancelled"]
        assert events[0].envelope["data"] == {"policy_id": policy_id, "customer_id": CLIENT_ID}
        assert events[0].envelope["producer"] == "policy-service"


def test_cancel_active_policy_requests_refund(app, client, make_policy):
    """FR-POL-08: cancelling ACTIVE within free-look emits policy.cancel_requested with a full refund."""
    today = datetime.now(UTC).date()
    policy_id = make_policy(status="ACTIVE", start_date=today, end_date=today + timedelta(days=364))
    resp = client.post(f"/api/policies/{policy_id}/cancel", json={"reason": "Free look"}, headers=admin_headers())
    assert resp.status_code == 200
    with app.app_context():
        events = {e.event_type: e.envelope["data"] for e in db.session.execute(select(OutboxEvent)).scalars()}
    assert events["policy.cancel_requested"]["refund_amount"] == {"amount": 1_250_000, "currency": "INR"}
    assert "policy.cancelled" in events


def test_cancel_invalid_state_is_409(client, make_policy):
    """FR-POL-04: REJECTED cannot be cancelled."""
    policy_id = make_policy(status="REJECTED")
    resp = client.post(f"/api/policies/{policy_id}/cancel", json={"reason": "whatever"}, headers=admin_headers())
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "INVALID_TRANSITION"


def test_cancel_other_customers_policy_is_404(client, make_policy):
    """FR-POL-11."""
    policy_id = make_policy(customer_id=OTHER_CLIENT_ID)
    resp = client.post(f"/api/policies/{policy_id}/cancel", json={"reason": "not mine"}, headers=client_headers())
    assert resp.status_code == 404


def test_cancel_requires_reason_and_role(client, make_policy):
    """FR-POL-08: reason is required."""
    policy_id = make_policy()
    url = f"/api/policies/{policy_id}/cancel"
    assert client.post(url, json={}, headers=client_headers()).status_code == 400
    assert client.post(url, json={"reason": "agent"}, headers=agent_headers()).status_code == 403
    resp = client.post(f"/api/policies/{uuid.uuid4()}/cancel", json={"reason": "gone"}, headers=admin_headers())
    assert resp.status_code == 404


# --------------------------------------------------------------------------- internal + admin


def test_internal_policy_exact_shape(client, make_policy):
    """CONTRACTS §3: GET /internal/policies/{id}."""
    policy_id = make_policy()
    resp = client.get(f"/internal/policies/{policy_id}", headers=service_headers())
    assert resp.status_code == 200
    body = resp.get_json()
    assert set(body) == {
        "id",
        "policy_number",
        "customer_id",
        "product_code",
        "product_line",
        "status",
        "sum_insured",
        "premium",
        "term_years",
        "start_date",
        "end_date",
        "quote_id",
    }
    assert body["premium"] == {"amount": 1_250_000, "currency": "INR"} and body["status"] == "PENDING_PAYMENT"
    assert client.get(f"/internal/policies/{uuid.uuid4()}", headers=service_headers()).status_code == 404
    assert client.get(f"/internal/policies/{policy_id}", headers=client_headers()).status_code == 403


def test_admin_stats(client, make_policy):
    """FR-ADM-01."""
    make_policy()
    make_policy(status="ACTIVE")
    make_policy(status="ACTIVE", customer_id=OTHER_CLIENT_ID)
    stats = client.get("/api/admin/policies/stats", headers=admin_headers()).get_json()
    assert stats["policies_total"] == 3
    assert stats["by_status"]["ACTIVE"] == 2 and stats["by_status"]["PENDING_PAYMENT"] == 1
    assert stats["by_line"]["HEALTH"] == 3 and stats["by_line"]["LIFE"] == 0
    assert stats["active_sum_insured"] == {"amount": 100_000_000, "currency": "INR"}
    assert stats["products_total"] >= 8
    assert client.get("/api/admin/policies/stats", headers=client_headers()).status_code == 403


def test_admin_audit_records_policy_creation(client, peers):
    """FR-ADM-02."""
    quote = _happy_peers(peers)
    policy_id = _apply(client, quote["id"]).get_json()["id"]
    audit = client.get("/api/admin/policies/audit?action=POLICY_CREATED", headers=admin_headers()).get_json()
    assert audit["total"] == 1 and audit["items"][0]["resource_id"] == policy_id
    assert audit["items"][0]["actor_id"] == CLIENT_ID
    assert client.get("/api/admin/policies/audit", headers=client_headers()).status_code == 403


def test_policy_version_column_is_optimistic_lock(app, make_policy):
    """skill.md §6/§13: concurrent writers -> 409 CONCURRENT_MODIFICATION."""
    policy_id = uuid.UUID(make_policy(status="PENDING_REVIEW"))
    with app.app_context():
        policy = db.session.get(Policy, policy_id)
        with db.engine.begin() as conn:  # another writer bumps the version behind our back
            conn.execute(update(Policy.__table__).where(Policy.__table__.c.id == policy_id).values(version=5))
        policy.review_reason = "stale write"
        with pytest.raises(Conflict) as exc:
            policies_service.commit()
        assert exc.value.code == "CONCURRENT_MODIFICATION"
