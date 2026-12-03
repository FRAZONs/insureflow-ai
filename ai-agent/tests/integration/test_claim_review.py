"""AI claim review queue, worker run and ADMIN API against the test Postgres (FR-AI-13, ADR-22)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
import responses
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.extensions import db
from app.models import ClaimReview, ClaimReviewRequest, ToolAudit
from insureflow_common.events import make_envelope
from insureflow_common.testing import auth_header
from review import INSUFFICIENT, REJECT, service
from review.worker import QUEUE, ROUTING_KEYS, handle_event
from tests.unit.test_claim_review_units import FakeReviewer, bundle, model_answer

from .conftest import ADMIN_SUB, CLIENT_SUB

CLAIMS = "http://claims-service:5005"
PDF = b"%PDF-1.4 hospital bill"


@pytest.fixture()
def claim_id():
    return uuid.uuid4()


@pytest.fixture()
def claims(claim_id):
    """Mocked claims-service /internal endpoints for one claim with one PDF."""
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        b = bundle()
        b["claim"]["id"] = str(claim_id)
        mock.add(responses.GET, f"{CLAIMS}/internal/claims/{claim_id}/review-bundle", json=b)
        mock.add(
            responses.GET,
            f"{CLAIMS}/internal/claims/{claim_id}/documents/d1/content",
            body=PDF,
            content_type="application/pdf",
        )
        mock.bundle = b
        yield mock


@pytest.fixture()
def ai_provider(runtime, monkeypatch):
    provider = FakeReviewer(model_answer())
    monkeypatch.setattr(runtime, "provider", provider)
    monkeypatch.setattr(runtime, "mode", "live")
    return provider


def _due_now(app, claim_id):
    with app.app_context():
        db.session.execute(
            text("UPDATE claim_review_requests SET due_at = now() - interval '1 second' WHERE claim_id = :c"),
            {"c": claim_id},
        )
        db.session.commit()


def _event(event_type, claim_id):
    return make_envelope(event_type, {"claim_id": str(claim_id)}, "claims-service")


def test_consumer_contract():
    """CONTRACTS §4: ai-agent-worker consumes the claim review events and kyc.document_uploaded (ADR-23)."""
    assert QUEUE == "ai-agent.events"
    assert set(ROUTING_KEYS) == {"claim.submitted", "claim.updated", "claim.document_uploaded", "kyc.document_uploaded"}


def test_events_upsert_one_debounced_request(app, claim_id):
    """FR-AI-13: a burst of events for one claim gives one pending review whose due time moves back."""
    with app.app_context():
        assert handle_event(_event("claim.submitted", claim_id)) is True
        first = db.session.get(ClaimReviewRequest, claim_id)
        due1, gen1 = first.due_at, first.generation
        db.session.expire_all()
        assert handle_event(_event("claim.document_uploaded", claim_id)) is True
        second = db.session.get(ClaimReviewRequest, claim_id)
        assert second.generation == gen1 + 1 and second.due_at >= due1
        assert second.trigger == "claim.document_uploaded"
        assert second.due_at > datetime.now(UTC) + timedelta(seconds=20)  # default debounce 30 s
        assert handle_event(_event("claim.approved", claim_id)) is False
        assert handle_event(make_envelope("claim.submitted", {"claim_id": "nope"}, "x")) is False
        assert db.session.query(ClaimReviewRequest).count() == 1


def test_worker_reviews_with_documents_and_stores_an_audited_advisory_row(app, claim_id, claims, ai_provider):
    """FR-AI-13: documents are read, the review is stored append-only, the run is audited, the queue drained."""
    with app.app_context():
        handle_event(_event("claim.submitted", claim_id))
    _due_now(app, claim_id)
    with app.app_context():
        assert service.process_next() is True
        assert service.process_next() is False
        row = db.session.execute(select(ClaimReview).where(ClaimReview.claim_id == claim_id)).scalar_one()
        assert row.status == "COMPLETED" and row.mode == "ai" and row.recommendation == "ACCEPT"
        assert row.suggested_amount == 4_200_000 and row.claim_number == "CLM-2026-000001"
        assert row.documents == [
            {
                "ref": "DOC-1",
                "id": "d1",
                "document_type": "MEDICAL_BILL",
                "mime_type": "application/pdf",
                "read": True,
                "skipped_reason": None,
            }
        ]
        assert db.session.get(ClaimReviewRequest, claim_id) is None
        audit_row = db.session.execute(select(ToolAudit).where(ToolAudit.tool == "claim_review")).scalar_one()
        assert audit_row.outcome == "REVIEWED" and audit_row.user_id == "ai-agent" and audit_row.role == "SERVICE"
    _, parts = ai_provider.calls[0]
    assert any(p["type"] == "document" and p["data"] == PDF for p in parts)


def test_demo_mode_is_rules_only_and_labelled(app, claim_id, claims):
    """FR-AI-09: without a live model the review says the documents were not read."""
    with app.app_context():
        row = service.run_review(claim_id, "manual")
        assert row.mode == "rules_only" and row.recommendation == INSUFFICIENT
        assert "not read" in row.summary


def test_rule_override_is_stored(app, claim_id, claims, ai_provider):
    claims.bundle["eligibility_problems"] = [{"field": "incident_date", "issue": "outside coverage period"}]
    claims.replace(responses.GET, f"{CLAIMS}/internal/claims/{claim_id}/review-bundle", json=claims.bundle)
    with app.app_context():
        row = service.run_review(claim_id, "manual")
        assert row.recommendation == REJECT and row.suggested_amount is None


def test_decided_or_unknown_claims_are_not_reviewed(app, claim_id, claims, ai_provider):
    claims.bundle["claim"]["status"] = "APPROVED"
    claims.replace(responses.GET, f"{CLAIMS}/internal/claims/{claim_id}/review-bundle", json=claims.bundle)
    with app.app_context():
        assert service.run_review(claim_id, "manual") is None
    claims.replace(responses.GET, f"{CLAIMS}/internal/claims/{claim_id}/review-bundle", status=404)
    with app.app_context():
        assert service.run_review(claim_id, "manual") is None
        assert db.session.query(ClaimReview).count() == 0
    assert ai_provider.calls == []


def test_failures_are_retried_then_recorded_as_failed(app, claim_id, claims, ai_provider):
    """A dependency outage or bad model output is retried with backoff, then stored as a FAILED review."""
    claims.replace(responses.GET, f"{CLAIMS}/internal/claims/{claim_id}/review-bundle", status=503)
    with app.app_context():
        service.request_review(claim_id, "claim.submitted", delay_seconds=0)
        max_attempts = app.config["CLAIM_REVIEW_MAX_ATTEMPTS"]
    for attempt in range(1, max_attempts + 1):
        _due_now(app, claim_id)
        with app.app_context():
            assert service.process_next() is True
            req = db.session.get(ClaimReviewRequest, claim_id)
            if attempt < max_attempts:
                assert req.attempts == attempt and req.last_error == "DEPENDENCY_UNAVAILABLE"
                assert req.due_at > datetime.now(UTC)
            else:
                assert req is None
    with app.app_context():
        row = db.session.execute(select(ClaimReview)).scalar_one()
        assert row.status == "FAILED" and row.error_code == "DEPENDENCY_UNAVAILABLE" and row.recommendation is None


def test_invalid_model_output_is_a_failure_not_a_recommendation(app, claim_id, claims, ai_provider):
    ai_provider.answer = "I think you should approve it"
    with app.app_context():
        service.request_review(claim_id, "claim.submitted", delay_seconds=0)
        service.process_next()
        assert db.session.query(ClaimReview).count() == 0
        assert db.session.get(ClaimReviewRequest, claim_id).last_error == "INVALID_MODEL_OUTPUT"


def test_new_event_during_a_review_keeps_the_request(app, claim_id, claims, ai_provider, monkeypatch):
    """A document uploaded while a review runs leads to another review."""
    real = service.run_review

    def run_and_upload(cid, trigger):
        service.request_review(cid, "claim.document_uploaded", delay_seconds=30)
        return real(cid, trigger)

    monkeypatch.setattr(service, "run_review", run_and_upload)
    with app.app_context():
        service.request_review(claim_id, "claim.submitted", delay_seconds=0)
        service.process_next()
        req = db.session.get(ClaimReviewRequest, claim_id)
        assert req is not None and req.trigger == "claim.document_uploaded" and req.generation == 2


def test_reviews_are_append_only(app, claim_id, claims):
    """A review is evidence of what was advised: the DB refuses UPDATE and DELETE."""
    with app.app_context():
        row = service.run_review(claim_id, "manual")
        review_id = row.id
    for sql in (
        "UPDATE claim_reviews SET recommendation = 'ACCEPT' WHERE id = :i",
        "DELETE FROM claim_reviews WHERE id = :i",
    ):
        with app.app_context():
            with pytest.raises(DBAPIError):
                db.session.execute(text(sql), {"i": review_id})
                db.session.flush()
            db.session.rollback()


# --------------------------------------------------------------------------- ADMIN API


def test_admin_reads_the_latest_review_and_history(app, client, claim_id, claims, ai_provider):
    """FR-AI-13: ADMIN sees the advisory recommendation, its evidence and the advisory notice."""
    with app.app_context():
        service.run_review(claim_id, "claim.submitted")
    resp = client.get(f"/api/agent/claim-reviews/{claim_id}", headers=auth_header(ADMIN_SUB, "ADMIN"))
    assert resp.status_code == 200
    body = resp.get_json()
    latest = body["latest"]
    assert latest["recommendation"] == "ACCEPT"
    assert latest["suggested_amount"] == {"amount": 4_200_000, "currency": "INR"}
    assert latest["findings"][0]["evidence"] == ["CLAIM", "DOC-1"]
    assert "advisory" in latest["advisory"].lower()
    assert [h["recommendation"] for h in body["history"]] == ["ACCEPT"]
    assert body["pending"] is None


def test_review_endpoints_are_admin_only(client, claim_id):
    """FR-AI-13: CLIENT and AGENT cannot see or trigger reviews; anonymous gets 401."""
    for headers, expected in (
        (auth_header(CLIENT_SUB, "CLIENT"), 403),
        (auth_header(str(uuid.uuid4()), "AGENT"), 403),
        ({}, 401),
    ):
        assert client.get(f"/api/agent/claim-reviews/{claim_id}", headers=headers).status_code == expected
        assert client.post(f"/api/agent/claim-reviews/{claim_id}/rerun", headers=headers).status_code == expected


def test_admin_rerun_queues_a_review_and_is_audited(app, client, claim_id):
    resp = client.post(f"/api/agent/claim-reviews/{claim_id}/rerun", headers=auth_header(ADMIN_SUB, "ADMIN"))
    assert resp.status_code == 202
    body = resp.get_json()
    assert body["latest"] is None and body["pending"]["trigger"] == "admin_rerun"
    with app.app_context():
        req = db.session.get(ClaimReviewRequest, claim_id)
        assert req.requested_by == ADMIN_SUB and req.due_at <= datetime.now(UTC)
        audit_row = db.session.execute(select(ToolAudit).where(ToolAudit.tool == "claim_review")).scalar_one()
        assert audit_row.outcome == "RERUN_REQUESTED" and audit_row.user_id == ADMIN_SUB
        assert json.loads(json.dumps(audit_row.args))["claim_id"] == str(claim_id)
