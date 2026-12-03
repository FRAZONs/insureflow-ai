"""AI claim review material: claim events and the ai-agent-only internal endpoints (FR-AI-13, ADR-22)."""

from __future__ import annotations

import io
import uuid

import responses

from app.extensions import db
from app.models import OutboxEvent
from insureflow_common.testing import auth_header

from ..conftest import POLICY_URL

PDF = b"%PDF-1.4\n%test document\n"
AI_AGENT = auth_header("ai-agent", "SERVICE")


def _upload(client, claim_id, headers, data=PDF, name="bill.pdf"):
    return client.post(
        f"/api/claims/{claim_id}/documents",
        data={"file": (io.BytesIO(data), name), "document_type": "MEDICAL_BILL"},
        headers=headers,
        content_type="multipart/form-data",
    )


def _events(app, event_type):
    with app.app_context():
        return [e.envelope for e in db.session.query(OutboxEvent).all() if e.event_type == event_type]


def test_submit_update_and_upload_write_review_events(app, client, submit, mock_policy, client_headers):
    """FR-AI-13: claim.submitted, claim.updated and claim.document_uploaded go to the outbox in the same transaction."""
    mock_policy()
    claim = submit().get_json()
    submitted = _events(app, "claim.submitted")
    assert [e["data"] for e in submitted] == [
        {"claim_id": claim["id"], "claim_number": claim["claim_number"], "policy_id": claim["policy_id"]}
    ]
    resp = client.patch(
        f"/api/claims/{claim['id']}", json={"description": "Three days in hospital, fever."}, headers=client_headers
    )
    assert resp.status_code == 200
    assert [e["data"]["changed"] for e in _events(app, "claim.updated")] == [["description"]]
    doc = _upload(client, claim["id"], client_headers).get_json()
    uploaded = _events(app, "claim.document_uploaded")
    assert [e["data"] for e in uploaded] == [
        {"claim_id": claim["id"], "document_id": doc["id"], "document_type": "MEDICAL_BILL"}
    ]


def test_review_bundle_has_no_customer_identity(app, client, submit, mock_policy, client_headers, customer_id):
    """FR-AI-13: bundle carries claim, coverage, eligibility, documents, minimized history; no identity fields."""
    mock_policy()
    earlier = submit(amount=200_000).get_json()
    claim = submit(amount=1_000_000).get_json()
    doc = _upload(client, claim["id"], client_headers).get_json()

    resp = client.get(f"/internal/claims/{claim['id']}/review-bundle", headers=AI_AGENT)
    assert resp.status_code == 200, resp.get_json()
    bundle = resp.get_json()
    assert bundle["claim"]["claim_number"] == claim["claim_number"]
    assert bundle["claim"]["claimed_amount"] == {"amount": 1_000_000, "currency": "INR"}
    assert bundle["policy"]["product_code"] == "HEALTH_SILVER"
    assert bundle["policy"]["status"] == "ACTIVE"
    assert bundle["eligibility_problems"] == []
    assert bundle["documents"] == [
        {
            "id": doc["id"],
            "document_type": "MEDICAL_BILL",
            "mime_type": "application/pdf",
            "size_bytes": len(PDF),
            "uploaded_on": bundle["documents"][0]["uploaded_on"],
        }
    ]
    history = bundle["previous_claims"]
    assert history["count"] == 1 and history["by_status"] == {"SUBMITTED": 1}
    assert history["recent"][0]["same_policy"] is True
    assert history["recent"][0]["claimed_amount"] == earlier["claimed_amount"]
    text = resp.get_data(as_text=True)
    for leaked in (customer_id, earlier["id"], "original_filename", "storage_key", "customer_id", "policy_number"):
        assert leaked not in text


def test_review_bundle_reports_eligibility_problems(client, submit, mock_policy, mocked, policy_id, customer_id):
    """FR-AI-13: eligibility is recomputed against the live policy (here it lapsed after submission)."""
    mock_policy()
    claim_id = submit().get_json()["id"]
    mocked.replace(
        responses.GET,
        f"{POLICY_URL}/internal/policies/{policy_id}",
        json={**_policy(policy_id, customer_id), "status": "LAPSED"},
    )
    bundle = client.get(f"/internal/claims/{claim_id}/review-bundle", headers=AI_AGENT).get_json()
    assert bundle["eligibility_problems"] == [{"field": "policy_id", "issue": "policy is LAPSED, not ACTIVE"}]


def _policy(policy_id, customer_id):
    from .conftest import policy_payload

    return policy_payload(policy_id, customer_id)


def test_review_bundle_fails_closed_when_policy_service_is_down(client, submit, mock_policy, mocked, policy_id):
    """FR-AI-13: no review without the policy (503, the reviewer retries)."""
    mock_policy()
    claim_id = submit().get_json()["id"]
    mocked.replace(responses.GET, f"{POLICY_URL}/internal/policies/{policy_id}", status=500)
    resp = client.get(f"/internal/claims/{claim_id}/review-bundle", headers=AI_AGENT)
    assert resp.status_code == 503


def test_document_content_returns_bytes_as_attachment(client, submit, mock_policy, client_headers):
    """FR-AI-13: the reviewer reads the stored bytes; the response is an attachment, never rendered."""
    mock_policy()
    claim_id = submit().get_json()["id"]
    doc_id = _upload(client, claim_id, client_headers).get_json()["id"]
    resp = client.get(f"/internal/claims/{claim_id}/documents/{doc_id}/content", headers=AI_AGENT)
    assert resp.status_code == 200
    assert resp.data == PDF
    assert resp.headers["Content-Type"] == "application/pdf"
    assert resp.headers["Content-Disposition"].startswith("attachment")
    other_claim = uuid.uuid4()
    assert client.get(f"/internal/claims/{other_claim}/documents/{doc_id}/content", headers=AI_AGENT).status_code == 404


def test_review_endpoints_admit_only_the_ai_agent_identity(client, submit, mock_policy, client_headers, admin_headers):
    """ADR-22: other services get 403, user tokens get 403, no token gets 401."""
    mock_policy()
    claim_id = submit().get_json()["id"]
    doc_id = _upload(client, claim_id, client_headers).get_json()["id"]
    for path in (
        f"/internal/claims/{claim_id}/review-bundle",
        f"/internal/claims/{claim_id}/documents/{doc_id}/content",
    ):
        assert client.get(path, headers=auth_header("billing-service", "SERVICE")).status_code == 403
        assert client.get(path, headers=admin_headers).status_code == 403
        assert client.get(path, headers=client_headers).status_code == 403
        assert client.get(path).status_code == 401
    assert client.get(f"/internal/claims/{uuid.uuid4()}/review-bundle", headers=AI_AGENT).status_code == 404
