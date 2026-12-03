"""AI KYC review queue, worker run and ADMIN API against the test Postgres (FR-AI-16, ADR-23)."""

from __future__ import annotations

import uuid

import pytest
import responses
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.extensions import db
from app.models import KycReview, KycReviewRequest, ToolAudit
from insureflow_common.events import make_envelope
from insureflow_common.testing import auth_header
from review import kyc_service
from review.kyc import INSUFFICIENT, VERIFY
from review.worker import handle_event
from tests.unit.test_claim_review_units import FakeReviewer
from tests.unit.test_kyc_review_units import PDF, answer, kyc_bundle

from .conftest import ADMIN_SUB, CLIENT_SUB

CUSTOMERS = "http://customer-service:5002"


@pytest.fixture()
def customer_id():
    return uuid.uuid4()


@pytest.fixture()
def customers(customer_id):
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        b = kyc_bundle(id=str(customer_id))
        mock.add(responses.GET, f"{CUSTOMERS}/internal/customers/{customer_id}/kyc-bundle", json=b)
        mock.add(
            responses.GET,
            f"{CUSTOMERS}/internal/customers/{customer_id}/documents/k1/content",
            body=PDF,
            content_type="application/pdf",
        )
        mock.bundle = b
        yield mock


@pytest.fixture()
def ai_provider(runtime, monkeypatch):
    provider = FakeReviewer(answer())
    monkeypatch.setattr(runtime, "provider", provider)
    monkeypatch.setattr(runtime, "mode", "live")
    return provider


def _event(customer_id):
    return make_envelope(
        "kyc.document_uploaded",
        {"customer_id": str(customer_id), "document_id": "k1", "doc_type": "AADHAAR"},
        "customer-service",
    )


def test_kyc_event_queues_a_debounced_review_and_the_worker_stores_it(app, customer_id, customers, ai_provider):
    """FR-AI-16: an upload event queues one review; the worker reads the document and stores an audited row."""
    with app.app_context():
        assert handle_event(_event(customer_id)) is True
        assert handle_event(_event(customer_id)) is True
        req = db.session.get(KycReviewRequest, customer_id)
        assert req.generation == 2 and req.trigger == "kyc.document_uploaded"
        assert handle_event(make_envelope("kyc.document_uploaded", {"customer_id": "nope"}, "x")) is False
        db.session.execute(
            text("UPDATE kyc_review_requests SET due_at = now() - interval '1 second' WHERE customer_id = :c"),
            {"c": customer_id},
        )
        db.session.commit()
        assert kyc_service.process_next() is True
        assert kyc_service.process_next() is False
        row = db.session.execute(select(KycReview).where(KycReview.customer_id == customer_id)).scalar_one()
        assert row.status == "COMPLETED" and row.recommendation == VERIFY and row.mode == "ai"
        assert row.documents[0]["seen"]["number_last4"] == "0124"
        audit_row = db.session.execute(select(ToolAudit).where(ToolAudit.tool == "kyc_review")).scalar_one()
        assert audit_row.outcome == "REVIEWED" and audit_row.role == "SERVICE"
    _, parts = ai_provider.calls[0]
    assert any(p["type"] == "document" and p["data"] == PDF for p in parts)


def test_verified_customers_are_not_reviewed(app, customer_id, customers, ai_provider):
    customers.bundle["customer"]["kyc_status"] = "VERIFIED"
    customers.replace(responses.GET, f"{CUSTOMERS}/internal/customers/{customer_id}/kyc-bundle", json=customers.bundle)
    with app.app_context():
        assert kyc_service.run_review(customer_id, "manual") is None
    assert ai_provider.calls == []


def test_demo_mode_is_rules_only(app, customer_id, customers):
    with app.app_context():
        row = kyc_service.run_review(customer_id, "manual")
        assert row.mode == "rules_only" and row.recommendation == INSUFFICIENT


def test_kyc_reviews_are_append_only(app, customer_id, customers):
    with app.app_context():
        review_id = kyc_service.run_review(customer_id, "manual").id
    for sql in (
        "UPDATE kyc_reviews SET recommendation = 'VERIFY' WHERE id = :i",
        "DELETE FROM kyc_reviews WHERE id = :i",
    ):
        with app.app_context():
            with pytest.raises(DBAPIError):
                db.session.execute(text(sql), {"i": review_id})
                db.session.flush()
            db.session.rollback()


def test_admin_reads_and_reruns_the_kyc_review(app, client, customer_id, customers, ai_provider):
    """FR-AI-16: ADMIN sees the advisory result and can queue a new one (audited)."""
    with app.app_context():
        kyc_service.run_review(customer_id, "kyc.document_uploaded")
    resp = client.get(f"/api/agent/kyc-reviews/{customer_id}", headers=auth_header(ADMIN_SUB, "ADMIN"))
    assert resp.status_code == 200
    latest = resp.get_json()["latest"]
    assert latest["recommendation"] == VERIFY and "advisory" in latest["advisory"].lower()
    assert latest["documents"][0]["seen"]["name_match"] == "YES"
    resp = client.post(f"/api/agent/kyc-reviews/{customer_id}/rerun", headers=auth_header(ADMIN_SUB, "ADMIN"))
    assert resp.status_code == 202 and resp.get_json()["pending"]["trigger"] == "admin_rerun"
    with app.app_context():
        outcomes = {
            r.outcome for r in db.session.execute(select(ToolAudit).where(ToolAudit.tool == "kyc_review")).scalars()
        }
        assert outcomes == {"REVIEWED", "RERUN_REQUESTED"}


def test_kyc_review_endpoints_are_admin_only(client, customer_id):
    for headers, expected in (
        (auth_header(CLIENT_SUB, "CLIENT"), 403),
        (auth_header(str(uuid.uuid4()), "AGENT"), 403),
        ({}, 401),
    ):
        assert client.get(f"/api/agent/kyc-reviews/{customer_id}", headers=headers).status_code == expected
        assert client.post(f"/api/agent/kyc-reviews/{customer_id}/rerun", headers=headers).status_code == expected
