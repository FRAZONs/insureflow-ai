"""AI KYC review material: kyc.document_uploaded event and the ai-agent-only endpoints (FR-AI-16, ADR-23)."""

from __future__ import annotations

import uuid

from app.extensions import db
from app.models import OutboxEvent
from insureflow_common.testing import auth_header

from .conftest import PNG_BYTES

AI_AGENT = auth_header("ai-agent", "SERVICE")


def test_upload_writes_the_kyc_event_without_identity_data(
    app, client, create_profile, client_id, client_headers, upload
):
    create_profile(client_id)
    doc = upload(client_id, client_headers, doc_type="PAN", id_number="ABCPE1234F").get_json()
    with app.app_context():
        events = [e.envelope for e in db.session.query(OutboxEvent).all()]
    assert [e["event_type"] for e in events] == ["kyc.document_uploaded"]
    assert events[0]["data"] == {"customer_id": client_id, "document_id": doc["id"], "doc_type": "PAN"}
    assert events[0]["producer"] == "customer-service"


def test_bundle_has_only_what_an_id_check_needs(client, create_profile, client_id, client_headers, upload):
    """FR-AI-16: name, DOB, address and documents (masked numbers); no gender, contact, income or smoker data."""
    create_profile(client_id)
    upload(client_id, client_headers, data=PNG_BYTES, doc_type="AADHAAR", filename="a.png", id_number="2345 6789 0124")
    resp = client.get(f"/internal/customers/{client_id}/kyc-bundle", headers=AI_AGENT)
    assert resp.status_code == 200, resp.get_json()
    body = resp.get_json()
    assert body["customer"]["full_name"] == "Asha Rao" and body["customer"]["date_of_birth"] == "1990-05-17"
    assert body["customer"]["address"]["pincode"]
    assert body["documents"][0]["id_number_masked"] == "XXXX-XXXX-0124"
    flat = str(body)
    for absent in ("gender", "FEMALE", "phone", "email", "income", "smoker", "234567890124"):
        assert absent not in flat
    content = client.get(
        f"/internal/customers/{client_id}/documents/{body['documents'][0]['id']}/content", headers=AI_AGENT
    )
    assert content.status_code == 200 and content.data == PNG_BYTES


def test_only_the_ai_agent_identity_reads_kyc_material(client, create_profile, client_id, client_headers, upload):
    create_profile(client_id)
    doc = upload(client_id, client_headers).get_json()
    urls = [
        f"/internal/customers/{client_id}/kyc-bundle",
        f"/internal/customers/{client_id}/documents/{doc['id']}/content",
    ]
    for url in urls:
        assert client.get(url, headers=auth_header("policy-service", "SERVICE")).status_code == 403
        assert client.get(url, headers=auth_header(str(uuid.uuid4()), "ADMIN")).status_code in (401, 403)
        assert client.get(url).status_code == 401
    other = f"/internal/customers/{uuid.uuid4()}/documents/{doc['id']}/content"
    assert client.get(other, headers=AI_AGENT).status_code == 404
