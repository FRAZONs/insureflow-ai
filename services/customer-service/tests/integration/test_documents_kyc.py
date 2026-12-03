from __future__ import annotations

import uuid

from insureflow_common.testing import auth_header

from .conftest import PDF_BYTES, PNG_BYTES


def test_upload_list_download(client, create_profile, client_id, client_headers, upload):
    """FR-CUS-04/06: upload moves KYC to PENDING; list and download (as attachment) work."""
    create_profile(client_id)
    resp = upload(client_id, client_headers, data=PNG_BYTES, doc_type="AADHAAR", filename="../../etc/a.png")
    assert resp.status_code == 201, resp.get_json()
    doc = resp.get_json()
    assert doc["mime_type"] == "image/png" and doc["doc_type"] == "AADHAAR" and doc["size_bytes"] == len(PNG_BYTES)
    assert doc["original_filename"] == "etc_a.png"
    assert client.get(f"/api/customers/{client_id}", headers=client_headers).get_json()["kyc_status"] == "PENDING"

    listing = client.get(f"/api/customers/{client_id}/documents", headers=client_headers).get_json()
    assert [d["id"] for d in listing["items"]] == [doc["id"]]

    dl = client.get(f"/api/customers/{client_id}/documents/{doc['id']}", headers=client_headers)
    assert dl.status_code == 200 and dl.data == PNG_BYTES
    assert dl.headers["Content-Disposition"].startswith("attachment")
    assert dl.mimetype == "image/png" and dl.headers["X-Content-Type-Options"] == "nosniff"


def test_upload_masks_identity_number(client, create_profile, client_id, client_headers, upload):
    """FR-CUS-05: only the masked number is stored and returned."""
    create_profile(client_id)
    resp = upload(client_id, client_headers, doc_type="AADHAAR", id_number="2345 6789 0124")
    assert resp.status_code == 201
    assert resp.get_json()["id_number_masked"] == "XXXX-XXXX-0124"
    assert "id_number" not in resp.get_json()
    bad = upload(client_id, client_headers, doc_type="PAN", id_number="NOTAPAN")
    assert bad.status_code == 400 and bad.get_json()["error"]["details"][0]["field"] == "id_number"


def test_driving_licence_alias(client, create_profile, client_id, client_headers, upload):
    """FR-CUS-04: DRIVING_LICENCE is accepted and stored as DRIVING_LICENSE."""
    create_profile(client_id)
    resp = upload(client_id, client_headers, doc_type="DRIVING_LICENCE")
    assert resp.status_code == 201 and resp.get_json()["doc_type"] == "DRIVING_LICENSE"


def test_upload_rejects_disallowed_type(client, create_profile, client_id, client_headers, upload):
    """FR-CUS-04: type is checked by magic bytes, not the extension."""
    create_profile(client_id)
    resp = upload(client_id, client_headers, data=b"MZ\x90\x00 not a pdf", filename="evil.pdf")
    assert resp.status_code == 415 and resp.get_json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_upload_rejects_large_file(client, create_profile, client_id, client_headers, upload):
    """FR-CUS-04: maximum 5 MB."""
    create_profile(client_id)
    resp = upload(client_id, client_headers, data=PDF_BYTES + b"0" * (5 * 1024 * 1024))
    assert resp.status_code == 413


def test_upload_validation(client, create_profile, client_id, client_headers, upload):
    create_profile(client_id)
    assert upload(client_id, client_headers, doc_type="VOTER_ID").status_code == 400
    resp = client.post(
        f"/api/customers/{client_id}/documents",
        data={"doc_type": "PAN"},
        headers=client_headers,
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400


def test_upload_access_rules(client, create_profile, client_headers, admin_headers, upload):
    """skill.md §10.4: other customers' documents are 404; ADMIN cannot upload (403); no token is 401."""
    other = create_profile()
    assert upload(other, client_headers).status_code == 404
    assert upload(other, admin_headers).status_code == 403
    assert upload(other, {}).status_code == 401


def test_document_download_other_customer_404(client, create_profile, client_headers, upload):
    other = create_profile()
    doc = upload(other, auth_header(other, "CLIENT")).get_json()
    assert client.get(f"/api/customers/{other}/documents/{doc['id']}", headers=client_headers).status_code == 404
    assert client.get(f"/api/customers/{other}/documents", headers=client_headers).status_code == 404
    own = auth_header(other, "CLIENT")
    assert client.get(f"/api/customers/{other}/documents/{uuid.uuid4()}", headers=own).status_code == 404


def test_kyc_verify_flow(client, create_profile, client_id, client_headers, admin_headers, upload):
    """FR-CUS-06/07: ADMIN verifies a PENDING KYC; it is audit-logged; further uploads are refused."""
    create_profile(client_id)
    url = f"/api/customers/{client_id}/kyc"
    # NOT_STARTED -> VERIFIED is not allowed.
    resp = client.put(url, json={"status": "VERIFIED"}, headers=admin_headers)
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "INVALID_KYC_TRANSITION"
    upload(client_id, client_headers)
    resp = client.put(url, json={"status": "VERIFIED"}, headers=admin_headers)
    assert resp.status_code == 200 and resp.get_json()["kyc_status"] == "VERIFIED"
    assert resp.get_json()["kyc_reviewed_at"] is not None
    resp = upload(client_id, client_headers)
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "KYC_ALREADY_VERIFIED"
    audit = client.get(f"/api/admin/customers/audit?action=KYC_VERIFIED&resource_id={client_id}", headers=admin_headers)
    assert audit.get_json()["total"] == 1


def test_kyc_reject_and_reupload(client, create_profile, client_id, client_headers, admin_headers, upload):
    """FR-CUS-06: REJECTED needs a reason; re-upload moves back to PENDING."""
    create_profile(client_id)
    upload(client_id, client_headers)
    url = f"/api/customers/{client_id}/kyc"
    resp = client.put(url, json={"status": "REJECTED"}, headers=admin_headers)
    assert resp.status_code == 400 and resp.get_json()["error"]["details"][0]["field"] == "reason"
    resp = client.put(url, json={"status": "REJECTED", "reason": "Blurry scan"}, headers=admin_headers)
    assert resp.status_code == 200
    assert resp.get_json()["kyc_status"] == "REJECTED" and resp.get_json()["kyc_rejection_reason"] == "Blurry scan"
    assert upload(client_id, client_headers).status_code == 201
    me = client.get("/api/customers/me", headers=client_headers).get_json()
    assert me["kyc_status"] == "PENDING" and me["kyc_rejection_reason"] is None


def test_kyc_decision_access_and_validation(client, create_profile, client_id, client_headers, admin_headers):
    """FR-CUS-07: only ADMIN can verify or reject KYC."""
    create_profile(client_id)
    url = f"/api/customers/{client_id}/kyc"
    assert client.put(url, json={"status": "VERIFIED"}, headers=client_headers).status_code == 403
    assert client.put(url, json={"status": "PENDING"}, headers=admin_headers).status_code == 400
    missing = f"/api/customers/{uuid.uuid4()}/kyc"
    assert client.put(missing, json={"status": "VERIFIED"}, headers=admin_headers).status_code == 404
