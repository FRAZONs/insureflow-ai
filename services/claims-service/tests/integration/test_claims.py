from __future__ import annotations

import re
import uuid
from datetime import timedelta

import requests
import responses

from app.extensions import db
from app.models import Claim, OutboxEvent
from insureflow_common.auth import undeclared_routes
from insureflow_common.testing import auth_header

from ..conftest import POLICY_URL
from .conftest import SUM_INSURED, claim_body, today


def test_every_route_declares_access(app):
    """skill.md §10: deny by default; no undeclared routes."""
    assert undeclared_routes(app) == []


# --------------------------------------------------------------------------- submission


def test_submit_claim_happy_path(submit, mock_policy, customer_id):
    """FR-CLM-01/09: eligible claim is created SUBMITTED with a CLM-YYYY-NNNNNN number."""
    mock_policy()
    resp = submit()
    assert resp.status_code == 201, resp.get_json()
    body = resp.get_json()
    assert re.fullmatch(rf"CLM-{today().year}-\d{{6}}", body["claim_number"])
    assert body["status"] == "SUBMITTED"
    assert body["customer_id"] == customer_id
    assert body["claimed_amount"] == {"amount": 1_000_000, "currency": "INR"}
    assert body["approved_amount"] is None
    assert body["version"] == 1
    assert [h["to_status"] for h in body["history"]] == ["SUBMITTED"]
    assert resp.headers["Location"].endswith(f"/api/claims/{body['id']}")


def test_claim_numbers_are_unique(submit, mock_policy):
    """FR-CLM-09."""
    mock_policy()
    first = submit().get_json()["claim_number"]
    second = submit().get_json()["claim_number"]
    assert first != second


def test_submit_requires_auth(client, policy_id):
    resp = client.post("/api/claims", json=claim_body(policy_id))
    assert resp.status_code == 401


def test_admin_and_agent_cannot_submit(client, policy_id, admin_headers):
    """ARCHITECTURE §3.5: POST is CLIENT (AGENT is denied in v1)."""
    assert client.post("/api/claims", json=claim_body(policy_id), headers=admin_headers).status_code == 403
    agent = auth_header(str(uuid.uuid4()), "AGENT")
    assert client.post("/api/claims", json=claim_body(policy_id), headers=agent).status_code == 403


def test_submit_validation_errors(client, client_headers, policy_id):
    """skill.md §11: schema validation -> 400 (unknown fields, float money, long description)."""
    bad = [
        claim_body(policy_id, extra="x"),
        claim_body(policy_id, claimed_amount={"amount": 10.5, "currency": "INR"}),
        claim_body(policy_id, claimed_amount={"amount": 0, "currency": "INR"}),
        claim_body(policy_id, description="x" * 2001),
        claim_body(policy_id, claim_type="NOPE"),
    ]
    for body in bad:
        resp = client.post("/api/claims", json=body, headers=client_headers)
        assert resp.status_code == 400, body
        assert resp.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_submit_inactive_policy_is_422(submit, mock_policy):
    """FR-CLM-01: policy must be ACTIVE."""
    mock_policy(status="EXPIRED")
    resp = submit()
    assert resp.status_code == 422
    err = resp.get_json()["error"]
    assert err["code"] == "CLAIM_NOT_ELIGIBLE"
    assert err["details"][0]["field"] == "policy_id"


def test_submit_incident_outside_period_is_422(submit, mock_policy):
    """FR-CLM-01: incident date within coverage period."""
    mock_policy(start=today() - timedelta(days=10))
    resp = submit(incident_date=(today() - timedelta(days=30)).isoformat())
    assert resp.status_code == 422
    assert resp.get_json()["error"]["details"][0]["field"] == "incident_date"


def test_submit_amount_above_sum_insured_is_422(submit, mock_policy):
    """FR-CLM-02: amount <= remaining sum insured."""
    mock_policy()
    resp = submit(amount=SUM_INSURED + 1)
    assert resp.status_code == 422
    assert resp.get_json()["error"]["details"][0]["field"] == "claimed_amount.amount"


def test_remaining_sum_insured_counts_approved_claims(submit, mock_policy, set_status):
    """FR-CLM-02: claimed <= sum insured minus already-approved amounts on the policy."""
    mock_policy()
    claim_id = submit(amount=SUM_INSURED).get_json()["id"]
    set_status(claim_id, "UNDER_REVIEW")
    assert (
        set_status(claim_id, "APPROVED", approved_amount={"amount": 40_000_000, "currency": "INR"}).status_code == 200
    )
    assert submit(amount=10_000_001).status_code == 422
    assert submit(amount=10_000_000).status_code == 201


def test_submit_policy_of_other_customer_is_404(submit, mock_policy):
    """FR-CLM-01 / skill.md §10.4: someone else's policy looks like it does not exist."""
    mock_policy(owner=str(uuid.uuid4()))
    resp = submit()
    assert resp.status_code == 404
    assert resp.get_json()["error"]["code"] == "POLICY_NOT_FOUND"


def test_submit_unknown_policy_is_404(submit, mocked, policy_id):
    mocked.add(responses.GET, f"{POLICY_URL}/internal/policies/{policy_id}", status=404, json={})
    assert submit().status_code == 404


def test_submit_policy_service_down_is_503(submit, mocked, policy_id):
    """ARCHITECTURE §4.1: Claims -> Policy fails closed with 503 + Retry-After."""
    mocked.add(
        responses.GET,
        f"{POLICY_URL}/internal/policies/{policy_id}",
        body=requests.ConnectionError("connection refused"),
    )
    resp = submit()
    assert resp.status_code == 503
    assert resp.get_json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert resp.headers["Retry-After"]


def test_submit_policy_service_5xx_is_503(submit, mocked, policy_id):
    mocked.add(responses.GET, f"{POLICY_URL}/internal/policies/{policy_id}", status=500, json={})
    assert submit().status_code == 503


def test_submit_policy_service_auth_failure_is_503(submit, mocked, policy_id):
    """Fail closed when the peer refuses our service token."""
    mocked.add(responses.GET, f"{POLICY_URL}/internal/policies/{policy_id}", status=403, json={})
    assert submit().status_code == 503


# --------------------------------------------------------------------------- reads and ownership


def test_get_own_claim_and_404_for_others(client, submit, mock_policy, client_headers, admin_headers):
    """FR-CLM-08 / skill.md §10.4: another CLIENT's claim is 404; ADMIN sees it; AGENT is 403."""
    mock_policy()
    claim_id = submit().get_json()["id"]
    assert client.get(f"/api/claims/{claim_id}", headers=client_headers).status_code == 200
    other = auth_header(str(uuid.uuid4()), "CLIENT")
    resp = client.get(f"/api/claims/{claim_id}", headers=other)
    assert resp.status_code == 404 and resp.get_json()["error"]["code"] == "CLAIM_NOT_FOUND"
    assert client.get(f"/api/claims/{claim_id}", headers=admin_headers).status_code == 200
    agent = auth_header(str(uuid.uuid4()), "AGENT")
    assert client.get(f"/api/claims/{claim_id}", headers=agent).status_code == 403


def test_get_unknown_claim_is_404(client, admin_headers):
    assert client.get(f"/api/claims/{uuid.uuid4()}", headers=admin_headers).status_code == 404


def test_admin_lists_claims_with_filters(client, submit, mock_policy, set_status, admin_headers, client_headers):
    """FR-CLM-08: ADMIN lists all claims with filters and pagination; CLIENT cannot."""
    mock_policy()
    first = submit().get_json()["id"]
    submit()
    set_status(first, "UNDER_REVIEW")
    page = client.get("/api/claims?per_page=10", headers=admin_headers).get_json()
    assert page["total"] == 2 and page["pages"] == 1
    filtered = client.get("/api/claims?status=UNDER_REVIEW", headers=admin_headers).get_json()
    assert [c["id"] for c in filtered["items"]] == [first]
    day = today().isoformat()
    assert client.get(f"/api/claims?from={day}&to={day}", headers=admin_headers).get_json()["total"] == 2
    future = (today() + timedelta(days=1)).isoformat()
    assert client.get(f"/api/claims?from={future}", headers=admin_headers).get_json()["total"] == 0
    assert client.get("/api/claims?status=NOPE", headers=admin_headers).status_code == 400
    assert client.get("/api/claims", headers=client_headers).status_code == 403


def test_customer_claims_listing(client, submit, mock_policy, customer_id, client_headers, admin_headers):
    """FR-CLM-08: CLIENT lists own claims (filter by status); others' list is 404; ADMIN any."""
    mock_policy()
    submit()
    own = client.get(f"/api/claims/customer/{customer_id}", headers=client_headers).get_json()
    assert own["total"] == 1
    none = client.get(f"/api/claims/customer/{customer_id}?status=APPROVED", headers=client_headers).get_json()
    assert none["total"] == 0
    assert client.get(f"/api/claims/customer/{uuid.uuid4()}", headers=client_headers).status_code == 404
    assert client.get(f"/api/claims/customer/{customer_id}", headers=admin_headers).get_json()["total"] == 1


# --------------------------------------------------------------------------- client edit


def test_client_edits_while_submitted(client, submit, mock_policy, client_headers, set_status):
    """A-05: PATCH allowed only while SUBMITTED; amount is re-checked against the policy."""
    mock_policy()
    claim_id = submit().get_json()["id"]
    resp = client.patch(
        f"/api/claims/{claim_id}",
        json={
            "description": "Updated: admitted for four days.",
            "claimed_amount": {"amount": 2_000, "currency": "INR"},
        },
        headers=client_headers,
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["claimed_amount"]["amount"] == 2_000 and body["version"] == 2
    too_much = {"claimed_amount": {"amount": SUM_INSURED + 1, "currency": "INR"}}
    assert client.patch(f"/api/claims/{claim_id}", json=too_much, headers=client_headers).status_code == 422
    assert client.patch(f"/api/claims/{claim_id}", json={}, headers=client_headers).status_code == 400
    set_status(claim_id, "UNDER_REVIEW")
    resp = client.patch(
        f"/api/claims/{claim_id}", json={"description": "Too late to edit now."}, headers=client_headers
    )
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "CLAIM_NOT_EDITABLE"


def test_other_client_cannot_edit(client, submit, mock_policy, admin_headers):
    mock_policy()
    claim_id = submit().get_json()["id"]
    other = auth_header(str(uuid.uuid4()), "CLIENT")
    body = {"description": "Hijacked description text."}
    assert client.patch(f"/api/claims/{claim_id}", json=body, headers=other).status_code == 404
    assert client.patch(f"/api/claims/{claim_id}", json=body, headers=admin_headers).status_code == 403


# --------------------------------------------------------------------------- admin status changes


def test_full_review_and_approval_writes_outbox(app, client, submit, mock_policy, set_status, admin_headers):
    """FR-CLM-03/04/05/07: transitions write history; APPROVED writes claim.approved to the outbox."""
    mock_policy()
    claim = submit().get_json()
    claim_id = claim["id"]
    assert set_status(claim_id, "UNDER_REVIEW", comment="Looking into it").status_code == 200
    resp = set_status(claim_id, "APPROVED", approved_amount={"amount": 900_000, "currency": "INR"}, comment="OK")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["status"] == "APPROVED"
    assert body["approved_amount"] == {"amount": 900_000, "currency": "INR"}
    assert [(h["from_status"], h["to_status"]) for h in body["history"]] == [
        (None, "SUBMITTED"),
        ("SUBMITTED", "UNDER_REVIEW"),
        ("UNDER_REVIEW", "APPROVED"),
    ]
    assert body["history"][-1]["actor_role"] == "ADMIN"
    with app.app_context():
        events = {e.event_type: e.envelope for e in db.session.query(OutboxEvent).all()}
        approved = [e for e in db.session.query(OutboxEvent).all() if e.event_type == "claim.approved"]
        status_changes = [e for e in db.session.query(OutboxEvent).all() if e.event_type == "claim.status_changed"]
    assert len(approved) == 1 and len(status_changes) == 2
    data = events["claim.approved"]["data"]
    assert data == {
        "claim_id": claim_id,
        "claim_number": claim["claim_number"],
        "policy_id": claim["policy_id"],
        "customer_id": claim["customer_id"],
        "approved_amount": {"amount": 900_000, "currency": "INR"},
    }
    assert events["claim.approved"]["producer"] == "claims-service"
    audit = client.get(f"/api/admin/claims/audit?action=CLAIM_APPROVED&resource_id={claim_id}", headers=admin_headers)
    assert audit.get_json()["total"] == 1


def test_invalid_transitions_are_409(submit, mock_policy, set_status):
    """FR-CLM-03: invalid transition returns 409 INVALID_TRANSITION."""
    mock_policy()
    claim_id = submit().get_json()["id"]
    for target in ("APPROVED", "REJECTED", "SETTLED", "SUBMITTED"):
        resp = set_status(claim_id, target, approved_amount=None, comment="x")
        assert resp.status_code == 409, target
        assert resp.get_json()["error"]["code"] == "INVALID_TRANSITION"
    set_status(claim_id, "UNDER_REVIEW")
    set_status(claim_id, "APPROVED", approved_amount={"amount": 1_000, "currency": "INR"})
    resp = set_status(claim_id, "SETTLED")
    assert resp.status_code == 409  # settlement only via payout.succeeded


def test_rejection_needs_reason_and_is_terminal(submit, mock_policy, set_status):
    """FR-CLM-05: REJECTED needs a reason; REJECTED is terminal."""
    mock_policy()
    claim_id = submit().get_json()["id"]
    set_status(claim_id, "UNDER_REVIEW")
    resp = set_status(claim_id, "REJECTED")
    assert resp.status_code == 400 and resp.get_json()["error"]["details"][0]["field"] == "comment"
    resp = set_status(claim_id, "REJECTED", comment="Not covered: pre-existing condition")
    assert resp.status_code == 200 and resp.get_json()["decision_comment"].startswith("Not covered")
    assert set_status(claim_id, "UNDER_REVIEW").status_code == 409


def test_approval_amount_rules(submit, mock_policy, set_status):
    """FR-CLM-05: APPROVED needs approved_amount <= claimed_amount."""
    mock_policy()
    claim_id = submit(amount=5_000).get_json()["id"]
    set_status(claim_id, "UNDER_REVIEW")
    assert set_status(claim_id, "APPROVED").status_code == 400
    resp = set_status(claim_id, "APPROVED", approved_amount={"amount": 5_001, "currency": "INR"})
    assert resp.status_code == 422 and resp.get_json()["error"]["code"] == "APPROVED_AMOUNT_EXCEEDS_CLAIMED"
    resp = set_status(claim_id, "UNDER_REVIEW", approved_amount={"amount": 1, "currency": "INR"})
    assert resp.status_code in (400, 409)


def test_approval_cannot_exceed_remaining_sum_insured(submit, mock_policy, set_status):
    """FR-CLM-02: two pending claims cannot together be approved above the sum insured."""
    mock_policy()
    first = submit(amount=SUM_INSURED).get_json()["id"]
    second = submit(amount=SUM_INSURED).get_json()["id"]
    for claim_id in (first, second):
        set_status(claim_id, "UNDER_REVIEW")
    assert set_status(first, "APPROVED", approved_amount={"amount": SUM_INSURED, "currency": "INR"}).status_code == 200
    resp = set_status(second, "APPROVED", approved_amount={"amount": 1, "currency": "INR"})
    assert resp.status_code == 422 and resp.get_json()["error"]["code"] == "EXCEEDS_REMAINING_SUM_INSURED"


def test_status_change_requires_admin(client, submit, mock_policy, client_headers):
    mock_policy()
    claim_id = submit().get_json()["id"]
    resp = client.put(f"/api/claims/{claim_id}/status", json={"status": "UNDER_REVIEW"}, headers=client_headers)
    assert resp.status_code == 403


def test_status_change_unknown_claim_is_404(set_status):
    assert set_status(str(uuid.uuid4()), "UNDER_REVIEW").status_code == 404


def test_claim_history_is_append_only(app, submit, mock_policy):
    """FR-CLM-04 / NFR-17: UPDATE on claim_history is refused by the database."""
    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    mock_policy()
    submit()
    with app.app_context():
        with pytest.raises(DBAPIError):
            db.session.execute(text("UPDATE claim_history SET comment = 'tampered'"))
            db.session.commit()
        db.session.rollback()
        with pytest.raises(DBAPIError):
            db.session.execute(text("DELETE FROM claim_history"))
            db.session.commit()
        db.session.rollback()


def test_stale_version_is_409(app, submit, mock_policy):
    """skill.md §13: optimistic-lock failures become 409 CONCURRENT_MODIFICATION."""
    import pytest
    from sqlalchemy import update

    from app.services import claims_service
    from insureflow_common.errors import Conflict

    mock_policy()
    claim_id = uuid.UUID(submit().get_json()["id"])
    with app.app_context():
        claim = db.session.get(Claim, claim_id)
        # Another writer bumps the version behind our back.
        with db.engine.begin() as conn:
            conn.execute(update(Claim.__table__).where(Claim.__table__.c.id == claim_id).values(version=7))
        claim.description = "Concurrent edit attempt."
        with pytest.raises(Conflict) as exc:
            claims_service._commit()
        assert exc.value.code == "CONCURRENT_MODIFICATION"


# --------------------------------------------------------------------------- admin endpoints


def test_admin_stats(client, submit, mock_policy, set_status, admin_headers, client_headers):
    """FR-ADM-01: counts by status, totals and approval rate."""
    mock_policy()
    a = submit(amount=1_000).get_json()["id"]
    b = submit(amount=2_000).get_json()["id"]
    submit(amount=3_000)
    for claim_id in (a, b):
        set_status(claim_id, "UNDER_REVIEW")
    set_status(a, "APPROVED", approved_amount={"amount": 800, "currency": "INR"})
    set_status(b, "REJECTED", comment="Duplicate claim")
    stats = client.get("/api/admin/claims/stats", headers=admin_headers).get_json()
    assert stats["claims_total"] == 3
    assert stats["by_status"]["APPROVED"] == 1 and stats["by_status"]["REJECTED"] == 1
    assert stats["by_status"]["SUBMITTED"] == 1 and stats["pending_review"] == 1
    assert stats["total_claimed"] == {"amount": 6_000, "currency": "INR"}
    assert stats["total_approved"] == {"amount": 800, "currency": "INR"}
    assert stats["approval_rate"] == 0.5
    assert client.get("/api/admin/claims/stats", headers=client_headers).status_code == 403


def test_admin_stats_empty(client, admin_headers):
    stats = client.get("/api/admin/claims/stats", headers=admin_headers).get_json()
    assert stats["claims_total"] == 0 and stats["approval_rate"] is None


def test_admin_audit(client, submit, mock_policy, admin_headers, client_headers):
    """FR-ADM-02."""
    mock_policy()
    submit()
    page = client.get("/api/admin/claims/audit?action=CLAIM_SUBMITTED", headers=admin_headers).get_json()
    assert page["total"] == 1 and page["items"][0]["resource_type"] == "claim"
    assert client.get("/api/admin/claims/audit", headers=client_headers).status_code == 403


def test_health_endpoints(client):
    assert client.get("/health/live").status_code == 200
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.get_json()["checks"]["migrations"]["ok"] is True
