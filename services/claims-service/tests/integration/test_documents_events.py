from __future__ import annotations

import io
import uuid
from pathlib import Path

from app.events import QUEUE, ROUTING_KEYS, consumer_config, handle_event
from app.extensions import db
from app.models import Claim, ClaimHistory, OutboxEvent, ProcessedEvent
from insureflow_common.events import make_envelope
from insureflow_common.testing import auth_header

PDF = b"%PDF-1.4\n%test document\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _upload(client, claim_id, headers, data=PDF, name="bill.pdf", document_type="MEDICAL_BILL"):
    form = {"file": (io.BytesIO(data), name)}
    if document_type is not None:
        form["document_type"] = document_type
    return client.post(
        f"/api/claims/{claim_id}/documents", data=form, headers=headers, content_type="multipart/form-data"
    )


# --------------------------------------------------------------------------- documents


def test_upload_and_list_documents(app, client, submit, mock_policy, client_headers, admin_headers):
    """FR-CLM-06: PDF/PNG accepted, stored under a random key, listed with metadata."""
    mock_policy()
    claim_id = submit().get_json()["id"]
    resp = _upload(client, claim_id, client_headers, name="../../etc/passwd.pdf")
    assert resp.status_code == 201, resp.get_json()
    doc = resp.get_json()
    assert doc["mime_type"] == "application/pdf" and doc["size_bytes"] == len(PDF)
    assert doc["document_type"] == "MEDICAL_BILL"
    assert "/" not in doc["original_filename"]
    assert "storage_key" not in doc
    assert _upload(client, claim_id, client_headers, data=PNG, name="photo.png", document_type=None).status_code == 201
    listed = client.get(f"/api/claims/{claim_id}/documents", headers=client_headers).get_json()
    assert [d["mime_type"] for d in listed] == ["application/pdf", "image/png"]
    assert len(client.get(f"/api/claims/{claim_id}", headers=admin_headers).get_json()["documents"]) == 2
    with app.app_context():
        claim = db.session.get(Claim, uuid.UUID(claim_id))
        key = claim.documents[0].storage_key
    assert key.startswith(f"claims/{claim_id}/") and "passwd" not in key
    assert (Path(app.config["STORAGE_LOCAL_ROOT"]) / key).read_bytes() == PDF


def test_owner_and_admin_download_documents(client, submit, mock_policy, client_headers, admin_headers):
    """FR-CLM-06: the claim's owner and ADMIN download a document as an attachment; others get 404."""
    mock_policy()
    claim_id = submit().get_json()["id"]
    doc_id = _upload(client, claim_id, client_headers).get_json()["id"]
    url = f"/api/claims/{claim_id}/documents/{doc_id}"
    for headers in (client_headers, admin_headers):
        resp = client.get(url, headers=headers)
        assert resp.status_code == 200 and resp.data == PDF
        assert resp.mimetype == "application/pdf"
        assert resp.headers["Content-Disposition"].startswith("attachment")
        assert resp.headers["Cache-Control"] == "private, no-store"
    assert client.get(url, headers=auth_header(str(uuid.uuid4()), "CLIENT")).status_code == 404
    assert client.get(url, headers=auth_header(str(uuid.uuid4()), "AGENT")).status_code == 403
    assert client.get(url).status_code == 401
    assert client.get(f"/api/claims/{claim_id}/documents/{uuid.uuid4()}", headers=admin_headers).status_code == 404


def test_upload_rejects_bad_type_and_size(client, submit, mock_policy, client_headers):
    """FR-CLM-06 / FR-CUS-04: magic bytes checked (415), max 5 MB (413), file required (400)."""
    mock_policy()
    claim_id = submit().get_json()["id"]
    assert _upload(client, claim_id, client_headers, data=b"MZ\x90\x00 not a pdf", name="x.pdf").status_code == 415
    big = PDF + b"0" * (5 * 1024 * 1024)
    assert _upload(client, claim_id, client_headers, data=big).status_code == 413
    resp = client.post(
        f"/api/claims/{claim_id}/documents", data={}, headers=client_headers, content_type="multipart/form-data"
    )
    assert resp.status_code == 400
    assert _upload(client, claim_id, client_headers, document_type="SELFIE").status_code == 400


def test_upload_limit_per_claim(app, client, submit, mock_policy, client_headers):
    """FR-CLM-06: up to 10 documents per claim."""
    mock_policy()
    claim_id = submit().get_json()["id"]
    for _ in range(10):
        assert _upload(client, claim_id, client_headers).status_code == 201
    resp = _upload(client, claim_id, client_headers)
    assert resp.status_code == 422 and resp.get_json()["error"]["code"] == "DOCUMENT_LIMIT_REACHED"


def test_upload_ownership(client, submit, mock_policy, admin_headers):
    """skill.md §10.4: another client's claim is 404; ADMIN cannot upload (403)."""
    mock_policy()
    claim_id = submit().get_json()["id"]
    other = auth_header(str(uuid.uuid4()), "CLIENT")
    assert _upload(client, claim_id, other).status_code == 404
    assert client.get(f"/api/claims/{claim_id}/documents", headers=other).status_code == 404
    assert _upload(client, claim_id, admin_headers).status_code == 403


def test_upload_to_closed_claim_is_409(client, submit, mock_policy, set_status, client_headers):
    mock_policy()
    claim_id = submit().get_json()["id"]
    set_status(claim_id, "UNDER_REVIEW")
    set_status(claim_id, "REJECTED", comment="Not covered")
    resp = _upload(client, claim_id, client_headers)
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "CLAIM_CLOSED"


# --------------------------------------------------------------------------- events


def _approved_claim(submit, mock_policy, set_status) -> str:
    mock_policy()
    claim_id = submit().get_json()["id"]
    set_status(claim_id, "UNDER_REVIEW")
    set_status(claim_id, "APPROVED", approved_amount={"amount": 500_000, "currency": "INR"})
    return claim_id


def _payout_event(claim_id: str) -> dict:
    return make_envelope(
        "payout.succeeded",
        {
            "payout_id": str(uuid.uuid4()),
            "claim_id": claim_id,
            "amount": {"amount": 500_000, "currency": "INR"},
            "paid_at": "2026-12-01T10:00:00Z",
        },
        "billing-service",
        correlation_id="test",
    )


def test_payout_succeeded_settles_claim_exactly_once(app, client, submit, mock_policy, set_status, admin_headers):
    """FR-CLM-07: payout.succeeded moves APPROVED -> SETTLED; a duplicate delivery has no effect."""
    claim_id = _approved_claim(submit, mock_policy, set_status)
    envelope = _payout_event(claim_id)
    with app.app_context():
        assert handle_event(envelope) is True
        assert handle_event(envelope) is False  # duplicate delivery
        claim = db.session.get(Claim, uuid.UUID(claim_id))
        assert claim.status == "SETTLED" and claim.settled_at is not None
        assert claim.payout_id == envelope["data"]["payout_id"]
        settled_rows = db.session.query(ClaimHistory).filter_by(claim_id=claim.id, to_status="SETTLED").count()
        assert settled_rows == 1
        assert db.session.query(ProcessedEvent).count() == 1
        changes = [
            e.envelope["data"]
            for e in db.session.query(OutboxEvent).filter_by(event_type="claim.status_changed").all()
            if e.envelope["data"]["to_status"] == "SETTLED"
        ]
        assert changes == [
            {
                "claim_id": claim_id,
                "customer_id": str(claim.customer_id),
                "from_status": "APPROVED",
                "to_status": "SETTLED",
            }
        ]
    body = client.get(f"/api/claims/{claim_id}", headers=admin_headers).get_json()
    assert body["status"] == "SETTLED"
    assert body["history"][-1]["actor_role"] == "SYSTEM"


def test_second_payout_event_for_settled_claim_is_noop(app, submit, mock_policy, set_status):
    claim_id = _approved_claim(submit, mock_policy, set_status)
    with app.app_context():
        assert handle_event(_payout_event(claim_id)) is True
        assert handle_event(_payout_event(claim_id)) is True  # different event id, recorded, no effect
        assert db.session.query(ClaimHistory).filter_by(to_status="SETTLED").count() == 1


def test_payout_for_unapproved_or_unknown_claim_is_ignored(app, submit, mock_policy):
    mock_policy()
    claim_id = submit().get_json()["id"]
    with app.app_context():
        assert handle_event(_payout_event(claim_id)) is True
        assert db.session.get(Claim, uuid.UUID(claim_id)).status == "SUBMITTED"
        assert handle_event(_payout_event(str(uuid.uuid4()))) is True
        assert handle_event(_payout_event("not-a-uuid")) is True


def test_unrelated_event_types_are_ignored(app):
    with app.app_context():
        assert handle_event(make_envelope("payment.succeeded", {}, "billing-service", "x")) is False
        assert db.session.query(ProcessedEvent).count() == 0


def test_consumer_config():
    """CONTRACTS §4: claims-service consumes payout.succeeded on claims-service.events."""
    cfg = consumer_config()
    assert cfg["queue"] == QUEUE == "claims-service.events"
    assert list(ROUTING_KEYS) == ["payout.succeeded"] == cfg["routing_keys"]
    assert cfg["handler"] is handle_event


def test_worker_command_registered(app):
    assert "worker" in app.cli.commands
