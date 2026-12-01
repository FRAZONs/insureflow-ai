from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError

from app.events.handlers import handle_event
from app.extensions import db
from app.models import AuditLog, OutboxEvent, Payment
from insureflow_common.events import make_envelope

from .conftest import PREMIUM

TOTAL = PREMIUM + PREMIUM * 18 // 100


@pytest.fixture()
def paid(policy, pay):
    return pay(policy).get_json()


def _refund(client, headers, payment_id, amount, key=None, reason="Free-look cancellation"):
    return client.post(
        f"/api/payments/{payment_id}/refund",
        json={"amount": {"amount": amount, "currency": "INR"}, "reason": reason},
        headers={**headers, "Idempotency-Key": str(key or uuid.uuid4())},
    )


def test_partial_then_full_refund(app, client, admin_headers, paid):
    """FR-BIL-04/07/08: partial -> PARTIALLY_REFUNDED, remainder -> REFUNDED, payment.refunded emitted."""
    resp = _refund(client, admin_headers, paid["id"], 100_000)
    assert resp.status_code == 201, resp.get_json()
    assert resp.get_json()["payment"]["status"] == "PARTIALLY_REFUNDED"
    resp = _refund(client, admin_headers, paid["id"], TOTAL - 100_000)
    assert resp.status_code == 201 and resp.get_json()["payment"]["status"] == "REFUNDED"
    assert resp.get_json()["payment"]["refunded_amount"]["amount"] == TOTAL
    with app.app_context():
        events = db.session.execute(select(OutboxEvent).where(OutboxEvent.event_type == "payment.refunded")).scalars()
        data = [e.envelope["data"] for e in events]
    assert len(data) == 2 and {d["amount"]["amount"] for d in data} == {100_000, TOTAL - 100_000}
    assert set(data[0]) == {"payment_id", "refund_id", "policy_id", "customer_id", "amount"}
    resp = _refund(client, admin_headers, paid["id"], 1)
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "PAYMENT_NOT_REFUNDABLE"


def test_refund_over_balance_is_422(client, admin_headers, paid):
    """FR-BIL-07: refund amount must be <= the refundable balance."""
    resp = _refund(client, admin_headers, paid["id"], TOTAL + 1)
    assert resp.status_code == 422 and resp.get_json()["error"]["code"] == "REFUND_EXCEEDS_BALANCE"
    assert _refund(client, admin_headers, paid["id"], 0).status_code == 400


def test_refund_is_idempotent(app, client, admin_headers, paid):
    """FR-BIL-05 (refund): same key replays, different body is 409, missing key is 400."""
    key = uuid.uuid4()
    first = _refund(client, admin_headers, paid["id"], 5000, key=key)
    again = _refund(client, admin_headers, paid["id"], 5000, key=key)
    assert first.status_code == 201 and again.status_code == 200 and again.get_json() == first.get_json()
    assert _refund(client, admin_headers, paid["id"], 6000, key=key).status_code == 409
    resp = client.post(
        f"/api/payments/{paid['id']}/refund",
        json={"amount": {"amount": 1, "currency": "INR"}, "reason": "test"},
        headers=admin_headers,
    )
    assert resp.status_code == 400
    with app.app_context():
        assert db.session.get(Payment, uuid.UUID(paid["id"])).refunded_amount == 5000


def test_refund_requires_admin_and_existing_succeeded_payment(client, client_headers, admin_headers, policy, pay):
    """FR-BIL-07: only ADMIN refunds; FAILED payments are not refundable; unknown -> 404."""
    failed = pay(policy, token="tok_declined").get_json()["error"]["details"][0]["issue"]
    assert _refund(client, client_headers, failed, 1).status_code == 403
    assert _refund(client, admin_headers, failed, 1).status_code == 409
    assert _refund(client, admin_headers, str(uuid.uuid4()), 1).status_code == 404


def _claim_approved(customer_id, claim_id=None, amount=500_000):
    return make_envelope(
        "claim.approved",
        {
            "claim_id": claim_id or str(uuid.uuid4()),
            "claim_number": "CLM-2026-000001",
            "policy_id": str(uuid.uuid4()),
            "customer_id": customer_id,
            "approved_amount": {"amount": amount, "currency": "INR"},
        },
        "claims-service",
    )


def test_claim_approved_creates_one_payout_even_if_delivered_twice(app, customer_id):
    """FR-BIL-09 / ADR-08: claim.approved -> one SUCCEEDED PAYOUT + payout.succeeded, exactly once."""
    envelope = _claim_approved(customer_id)
    with app.app_context():
        assert handle_event(envelope) is True
        assert handle_event(envelope) is False  # duplicate delivery
        payouts = db.session.execute(select(Payment).where(Payment.type == "PAYOUT")).scalars().all()
        assert len(payouts) == 1
        assert payouts[0].status == "SUCCEEDED" and payouts[0].amount == 500_000
        events = db.session.execute(select(OutboxEvent).where(OutboxEvent.event_type == "payout.succeeded")).scalars()
        data = [e.envelope["data"] for e in events]
        assert data == [
            {
                "payout_id": str(payouts[0].id),
                "claim_id": envelope["data"]["claim_id"],
                "amount": {"amount": 500_000, "currency": "INR"},
                "paid_at": data[0]["paid_at"],
            }
        ]


def test_second_event_for_same_claim_does_not_pay_twice(app, customer_id):
    claim_id = str(uuid.uuid4())
    with app.app_context():
        handle_event(_claim_approved(customer_id, claim_id))
        handle_event(_claim_approved(customer_id, claim_id))
        count = db.session.execute(select(func.count(Payment.id)).where(Payment.type == "PAYOUT")).scalar_one()
        assert count == 1


def test_invalid_claim_event_raises_and_is_not_recorded(app, customer_id):
    """A poison message raises (-> retry/DLQ) and leaves no processed_events row."""
    envelope = _claim_approved(customer_id)
    envelope["data"]["approved_amount"] = {"amount": 1.5, "currency": "INR"}
    with app.app_context():
        with pytest.raises(ValueError):
            handle_event(envelope)
        assert db.session.execute(select(func.count(Payment.id))).scalar_one() == 0


def test_unknown_event_is_ignored(app):
    with app.app_context():
        assert handle_event(make_envelope("policy.activated", {}, "policy-service")) is False


def test_payout_visible_to_customer(app, client, client_headers, customer_id):
    with app.app_context():
        handle_event(_claim_approved(customer_id))
    items = client.get(f"/api/payments/customer/{customer_id}", headers=client_headers).get_json()["items"]
    assert len(items) == 1 and items[0]["type"] == "PAYOUT" and items[0]["claim_id"]


def test_admin_stats(app, client, admin_headers, client_headers, customer_id, paid):
    """FR-BIL-10: revenue aggregates."""
    _refund(client, admin_headers, paid["id"], 1000)
    with app.app_context():
        handle_event(_claim_approved(customer_id, amount=7000))
    assert client.get("/api/admin/billing/stats", headers=client_headers).status_code == 403
    stats = client.get("/api/admin/billing/stats", headers=admin_headers).get_json()
    assert stats["total_collected"] == {"amount": TOTAL, "currency": "INR"}
    assert stats["total_refunded"]["amount"] == 1000 and stats["refunds_count"] == 1
    assert stats["net_revenue"]["amount"] == TOTAL - 1000
    assert stats["total_payouts"]["amount"] == 7000
    assert stats["revenue_last_30_days"]["amount"] == TOTAL
    assert stats["payments_by_status"]["PARTIALLY_REFUNDED"] == 1 and stats["payments_by_status"]["SUCCEEDED"] == 1
    assert stats["payments_by_type"] == {"PREMIUM": 1, "PAYOUT": 1}


def test_admin_audit(client, admin_headers, paid):
    """FR-ADM-02: payments are audited."""
    audit = client.get("/api/admin/billing/audit?action=PAYMENT_SUCCEEDED", headers=admin_headers).get_json()
    assert audit["total"] == 1 and audit["items"][0]["resource_id"] == paid["id"]
    by_id = client.get(f"/api/admin/billing/audit?resource_id={paid['id']}", headers=admin_headers).get_json()
    assert by_id["total"] == 1


def test_audit_log_is_append_only(app, paid):
    """NFR-17."""
    with app.app_context():
        row = db.session.execute(select(AuditLog)).scalars().first()
        row.action = "TAMPERED"
        with pytest.raises(DBAPIError):
            db.session.commit()
        db.session.rollback()


def test_config_get_put_changes_tax(app, mocked, client, admin_headers, client_headers, customer_id, pay):
    """FR-ADM-03 / FR-BIL-06: GST rate is configurable."""
    from ..conftest import POLICY_URL
    from .conftest import policy_body

    assert client.get("/api/admin/billing/config", headers=admin_headers).get_json() == {"tax_rate_bps": 1800}
    assert (
        client.put("/api/admin/billing/config", json={"tax_rate_bps": 20000}, headers=admin_headers).status_code == 400
    )
    assert (
        client.put("/api/admin/billing/config", json={"tax_rate_bps": 500}, headers=client_headers).status_code == 403
    )
    resp = client.put("/api/admin/billing/config", json={"tax_rate_bps": 500}, headers=admin_headers)
    assert resp.status_code == 200 and resp.get_json() == {"tax_rate_bps": 500}
    client.put("/api/admin/billing/config", json={"tax_rate_bps": 1200}, headers=admin_headers)
    policy_id = str(uuid.uuid4())
    mocked.get(f"{POLICY_URL}/internal/policies/{policy_id}", json=policy_body(policy_id, customer_id))
    body = pay(policy_id).get_json()
    assert body["tax_rate_bps"] == 1200 and body["tax"]["amount"] == PREMIUM * 12 // 100
