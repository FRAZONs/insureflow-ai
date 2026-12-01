from __future__ import annotations

import uuid

import requests
from sqlalchemy import func, select

from app.extensions import db
from app.models import IdempotencyKey, Invoice, OutboxEvent, Payment
from insureflow_common.auth import undeclared_routes
from insureflow_common.testing import auth_header

from ..conftest import POLICY_URL
from .conftest import PREMIUM, policy_body

TOTAL = PREMIUM + PREMIUM * 18 // 100


def _outbox(app, event_type):
    with app.app_context():
        return [
            row.envelope
            for row in db.session.execute(select(OutboxEvent).where(OutboxEvent.event_type == event_type)).scalars()
        ]


def _count(app, model):
    with app.app_context():
        return db.session.execute(select(func.count()).select_from(model)).scalar_one()


def test_every_route_declares_access(app):
    """skill.md §10: deny by default; no undeclared routes."""
    assert undeclared_routes(app) == []


def test_successful_payment_creates_invoice_and_event(app, client, client_headers, policy, pay, customer_id):
    """FR-BIL-01/02/06/08: tok_success -> 201, premium + GST, invoice, payment.succeeded in the outbox."""
    resp = pay(policy, brand="MASTERCARD", last4="1111")
    assert resp.status_code == 201, resp.get_json()
    body = resp.get_json()
    assert body["status"] == "SUCCEEDED" and body["type"] == "PREMIUM"
    assert body["amount"] == {"amount": TOTAL, "currency": "INR"}
    assert body["premium"]["amount"] == PREMIUM and body["tax"]["amount"] == TOTAL - PREMIUM
    assert body["card_brand"] == "VISA" and body["card_last4"] == "4242"
    assert resp.headers["Location"] == f"/api/payments/{body['id']}"
    assert "payment_token" not in body

    invoice = client.get(f"/api/invoices/{body['invoice_id']}", headers=client_headers).get_json()
    assert invoice["invoice_number"].startswith("INV-") and len(invoice["invoice_number"]) == 15
    assert [line["description"] for line in invoice["lines"]] == ["PREMIUM", "GST @ 18.00%", "TOTAL"]
    assert invoice["total"]["amount"] == TOTAL and invoice["simulated"] is True

    events = _outbox(app, "payment.succeeded")
    assert len(events) == 1
    data = events[0]["data"]
    assert data == {
        "payment_id": body["id"],
        "policy_id": policy,
        "customer_id": customer_id,
        "amount": {"amount": TOTAL, "currency": "INR"},
        "invoice_id": body["invoice_id"],
        "paid_at": data["paid_at"],
    }
    assert data["paid_at"].endswith("Z") and events[0]["producer"] == "billing-service"


def test_invoice_html_view(client, client_headers, policy, pay):
    """FR-BIL-06: printable HTML view."""
    invoice_id = pay(policy).get_json()["invoice_id"]
    resp = client.get(f"/api/invoices/{invoice_id}", headers={**client_headers, "Accept": "text/html"})
    assert resp.status_code == 200 and resp.content_type.startswith("text/html")
    assert b"INV-" in resp.data and b"Simulated payment" in resp.data


def test_invoice_numbers_are_unique(app, mocked, client, customer_id, pay):
    """FR-BIL-06: unique invoice numbers."""
    numbers = set()
    for _ in range(2):
        policy_id = str(uuid.uuid4())
        mocked.get(f"{POLICY_URL}/internal/policies/{policy_id}", json=policy_body(policy_id, customer_id))
        invoice_id = pay(policy_id).get_json()["invoice_id"]
        with app.app_context():
            numbers.add(db.session.get(Invoice, uuid.UUID(invoice_id)).invoice_number)
    assert len(numbers) == 2


def test_declined_payment_is_402_and_emits_failed(app, policy, pay):
    """FR-BIL-02/08: tok_declined -> 402 PAYMENT_DECLINED, FAILED payment, payment.failed event."""
    resp = pay(policy, token="tok_declined")
    assert resp.status_code == 402
    assert resp.get_json()["error"]["code"] == "PAYMENT_DECLINED"
    with app.app_context():
        payment = db.session.execute(select(Payment)).scalar_one()
        assert payment.status == "FAILED" and payment.failure_reason == "CARD_DECLINED"
    events = _outbox(app, "payment.failed")
    assert len(events) == 1 and events[0]["data"]["reason"] == "CARD_DECLINED"
    assert _count(app, Invoice) == 0


def test_insufficient_funds_is_402(policy, pay):
    """FR-BIL-02: tok_insufficient_funds -> 402."""
    resp = pay(policy, token="tok_insufficient_funds")
    assert resp.status_code == 402 and resp.get_json()["error"]["code"] == "PAYMENT_DECLINED"


def test_timeout_leaves_payment_pending_202(app, client, client_headers, policy, pay):
    """FR-BIL-02/04: tok_timeout -> 202, payment PENDING, no event."""
    resp = pay(policy, token="tok_timeout")
    assert resp.status_code == 202 and resp.get_json()["status"] == "PENDING"
    assert client.get(resp.headers["Location"], headers=client_headers).get_json()["status"] == "PENDING"
    assert _count(app, OutboxEvent) == 0


def test_idempotent_replay_returns_stored_response(app, policy, pay):
    """FR-BIL-05: same key + same body -> 200 with the original result; charged once."""
    key = uuid.uuid4()
    first = pay(policy, key=key)
    second = pay(policy, key=key)
    assert first.status_code == 201 and second.status_code == 200
    assert second.get_json() == first.get_json()
    assert second.headers["Idempotent-Replayed"] == "true"
    assert _count(app, Payment) == 1 and len(_outbox(app, "payment.succeeded")) == 1


def test_idempotent_replay_of_decline(app, policy, pay):
    """FR-BIL-05: a declined attempt replays the same 402 without a second charge."""
    key = uuid.uuid4()
    assert pay(policy, token="tok_declined", key=key).status_code == 402
    again = pay(policy, token="tok_declined", key=key)
    assert again.status_code == 402 and again.get_json()["error"]["code"] == "PAYMENT_DECLINED"
    assert _count(app, Payment) == 1


def test_key_reuse_with_different_body_is_409(app, policy, pay):
    """FR-BIL-05 / skill.md §5.5: same key + different body -> 409 IDEMPOTENCY_KEY_REUSED."""
    key = uuid.uuid4()
    assert pay(policy, token="tok_declined", key=key).status_code == 402
    resp = pay(policy, token="tok_success", key=key)
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_keys_are_scoped_per_user(app, mocked, pay):
    """FR-BIL-05: the stored key is bound to the user."""
    key = uuid.uuid4()
    for _ in range(2):
        cust = str(uuid.uuid4())
        policy_id = str(uuid.uuid4())
        mocked.get(f"{POLICY_URL}/internal/policies/{policy_id}", json=policy_body(policy_id, cust))
        assert pay(policy_id, key=key, headers=auth_header(cust, "CLIENT")).status_code == 201
    assert _count(app, IdempotencyKey) == 2


def test_missing_or_invalid_idempotency_key_is_400(policy, pay):
    """FR-BIL-05: Idempotency-Key is required and must be a UUID."""
    resp = pay(policy, key=False)
    assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"
    resp = pay(policy, key="not-a-uuid")
    assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "INVALID_IDEMPOTENCY_KEY"


def test_body_validation(client, client_headers):
    """skill.md §11: unknown fields and bad tokens are rejected; no card numbers accepted."""
    headers = {**client_headers, "Idempotency-Key": str(uuid.uuid4())}
    resp = client.post(
        "/api/payments",
        json={"policy_id": str(uuid.uuid4()), "payment_token": "tok_success", "card_number": "4242424242424242"},
        headers=headers,
    )
    assert resp.status_code == 400
    resp = client.post("/api/payments", json={"policy_id": "x", "payment_token": "4242"}, headers=headers)
    assert resp.status_code == 400


def test_policy_service_down_is_503(mocked, customer_id, pay, app):
    """ARCHITECTURE §4.1: fail closed when policy-service is unavailable."""
    policy_id = str(uuid.uuid4())
    mocked.get(f"{POLICY_URL}/internal/policies/{policy_id}", body=requests.ConnectionError("down"))
    resp = pay(policy_id)
    assert resp.status_code == 503 and resp.get_json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert "Retry-After" in resp.headers
    assert _count(app, Payment) == 0 and _count(app, IdempotencyKey) == 0


def test_policy_service_5xx_is_503(mocked, pay):
    policy_id = str(uuid.uuid4())
    mocked.get(f"{POLICY_URL}/internal/policies/{policy_id}", status=500, json={})
    assert pay(policy_id).status_code == 503


def test_policy_service_malformed_premium_is_503(mocked, customer_id, pay):
    policy_id = str(uuid.uuid4())
    body = policy_body(policy_id, customer_id)
    body["premium"] = {"amount": 12.5, "currency": "INR"}
    mocked.get(f"{POLICY_URL}/internal/policies/{policy_id}", json=body)
    assert pay(policy_id).status_code == 503


def test_other_customers_policy_is_404(mocked, pay):
    """FR-BIL-01 / skill.md §10.4: another customer's policy -> 404."""
    policy_id = str(uuid.uuid4())
    mocked.get(f"{POLICY_URL}/internal/policies/{policy_id}", json=policy_body(policy_id, str(uuid.uuid4())))
    resp = pay(policy_id)
    assert resp.status_code == 404 and resp.get_json()["error"]["code"] == "POLICY_NOT_FOUND"


def test_unknown_policy_is_404(mocked, pay):
    policy_id = str(uuid.uuid4())
    mocked.get(f"{POLICY_URL}/internal/policies/{policy_id}", status=404, json={})
    assert pay(policy_id).status_code == 404


def test_policy_not_pending_payment_is_409(mocked, customer_id, pay):
    """FR-BIL-01: only PENDING_PAYMENT policies are payable."""
    policy_id = str(uuid.uuid4())
    mocked.get(f"{POLICY_URL}/internal/policies/{policy_id}", json=policy_body(policy_id, customer_id, status="ACTIVE"))
    resp = pay(policy_id)
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "POLICY_NOT_PAYABLE"


def test_second_payment_for_paid_policy_is_409(policy, pay):
    """FR-BIL-01: never charge twice for the same policy (new key)."""
    assert pay(policy).status_code == 201
    resp = pay(policy)
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "POLICY_ALREADY_PAID"


def test_auth_and_roles(client, policy, admin_headers):
    """skill.md §10: 401 without a token; ADMIN/AGENT cannot pay; AGENT denied in v1."""
    assert client.post("/api/payments", json={}).status_code == 401
    headers = {**admin_headers, "Idempotency-Key": str(uuid.uuid4())}
    assert (
        client.post(
            "/api/payments", json={"policy_id": policy, "payment_token": "tok_success"}, headers=headers
        ).status_code
        == 403
    )
    agent = auth_header(str(uuid.uuid4()), "AGENT")
    assert client.get(f"/api/payments/customer/{uuid.uuid4()}", headers=agent).status_code == 403


def test_get_payment_ownership(client, client_headers, admin_headers, policy, pay):
    """skill.md §10.4: own payment 200, others' payment 404, ADMIN sees all."""
    payment_id = pay(policy).get_json()["id"]
    assert client.get(f"/api/payments/{payment_id}", headers=client_headers).status_code == 200
    other = auth_header(str(uuid.uuid4()), "CLIENT")
    resp = client.get(f"/api/payments/{payment_id}", headers=other)
    assert resp.status_code == 404 and resp.get_json()["error"]["code"] == "PAYMENT_NOT_FOUND"
    assert client.get(f"/api/payments/{payment_id}", headers=admin_headers).status_code == 200


def test_invoice_ownership(client, admin_headers, policy, pay):
    invoice_id = pay(policy).get_json()["invoice_id"]
    other = auth_header(str(uuid.uuid4()), "CLIENT")
    assert client.get(f"/api/invoices/{invoice_id}", headers=other).status_code == 404
    assert client.get(f"/api/invoices/{invoice_id}", headers=admin_headers).status_code == 200


def test_customer_payment_list(client, client_headers, admin_headers, customer_id, policy, pay):
    """FR-BIL-10: own history for CLIENT; others -> 404; ADMIN any."""
    pay(policy)
    own = client.get(f"/api/payments/customer/{customer_id}", headers=client_headers).get_json()
    assert own["total"] == 1
    assert client.get(f"/api/payments/customer/{uuid.uuid4()}", headers=client_headers).status_code == 404
    assert client.get(f"/api/payments/customer/{customer_id}", headers=admin_headers).get_json()["total"] == 1


def test_admin_list_filters(mocked, client, customer_id, admin_headers, client_headers, pay):
    """FR-BIL-10: ADMIN filters by status, type and date range; CLIENT is 403."""
    for token in ("tok_success", "tok_declined"):
        policy_id = str(uuid.uuid4())
        mocked.get(f"{POLICY_URL}/internal/policies/{policy_id}", json=policy_body(policy_id, customer_id))
        pay(policy_id, token=token)
    assert client.get("/api/payments", headers=client_headers).status_code == 403
    assert client.get("/api/payments", headers=admin_headers).get_json()["total"] == 2
    failed = client.get("/api/payments?status=FAILED&type=PREMIUM", headers=admin_headers).get_json()
    assert failed["total"] == 1 and failed["items"][0]["status"] == "FAILED"
    assert client.get("/api/payments?type=PAYOUT", headers=admin_headers).get_json()["total"] == 0
    today = client.get("/api/payments?from=2000-01-01&to=2999-12-31", headers=admin_headers).get_json()
    assert today["total"] == 2
    assert client.get("/api/payments?to=2000-01-01", headers=admin_headers).get_json()["total"] == 0
    assert client.get("/api/payments?status=BOGUS", headers=admin_headers).status_code == 400
