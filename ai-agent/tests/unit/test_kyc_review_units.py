"""AI KYC review: rules, output validation, bias guard and overrides (FR-AI-16, ADR-23). No DB, no network."""

from __future__ import annotations

import json
import pathlib
from datetime import date

from review.engine import LoadedDocument
from review.kyc import INSUFFICIENT, REJECT, VERIFY, kyc_review, kyc_rule_checks, validate_kyc
from tests.unit.test_claim_review_units import FakeReviewer

TODAY = date(2026, 12, 3)
PDF = b"%PDF-1.4 aadhaar"


def kyc_bundle(**customer):
    return {
        "customer": {
            "id": "c1",
            "full_name": "Asha Verma",
            "date_of_birth": "1990-05-14",
            "kyc_status": "PENDING",
            "address": {"line1": "12 MG Road", "line2": None, "city": "Pune", "state": "MH", "pincode": "411001"},
            **customer,
        },
        "documents": [
            {
                "id": "k1",
                "doc_type": "AADHAAR",
                "id_number_masked": "XXXX-XXXX-0124",
                "mime_type": "application/pdf",
                "size_bytes": len(PDF),
                "uploaded_on": "2026-12-03",
            }
        ],
    }


def docs(data=PDF, doc_type="AADHAAR"):
    return [LoadedDocument("DOC-1", "k1", doc_type, "application/pdf", data)]


def answer(**overrides):
    a = {
        "recommendation": "VERIFY",
        "confidence": "HIGH",
        "summary": "The Aadhaar card shows the same name and date of birth as the profile.",
        "documents": [
            {
                "ref": "DOC-1",
                "type_seen": "AADHAAR",
                "name_match": "YES",
                "dob_match": "YES",
                "address_match": "YES",
                "number_last4": "0124",
                "expiry_date": None,
                "edit_signs": [],
                "legible": True,
            }
        ],
        "findings": [{"type": "SUPPORTS", "text": "Name and date of birth match.", "evidence": ["DOC-1", "PROFILE"]}],
    }
    a.update(overrides)
    return a


def doc_answer(**fields):
    a = answer()
    a["documents"][0].update(fields)
    return a


def run(a, bundle=None, documents=None):
    provider = FakeReviewer(a)
    out = kyc_review(bundle or kyc_bundle(), documents or docs(), [], provider, TODAY)
    return out, provider


def test_matching_document_can_be_verified():
    """FR-AI-16: an identity document that matches the profile, number and all, may be advised VERIFY."""
    out, provider = run(answer())
    assert out["recommendation"] == VERIFY and out["mode"] == "ai"
    check = next(c for c in out["rule_checks"] if c["id"] == "DOC_MATCH_DOC-1")
    assert check["status"] == "PASS"
    assert out["documents"][0]["seen"]["number_last4"] == "0124"
    _, parts = provider.calls[0]
    assert any(p["type"] == "document" and p["data"] == PDF for p in parts)
    # The model sees only the masked number on record, never a full one.
    assert "XXXX-XXXX-0124" in parts[0]["text"] and "kyc_status" not in parts[0]["text"]


def test_verify_is_blocked_when_the_number_differs():
    """FR-AI-16: last 4 characters read from the card must match the number entered at upload."""
    out, _ = run(doc_answer(number_last4="9999"))
    assert out["recommendation"] == INSUFFICIENT
    assert any("VERIFY" in n for n in out["guard_notes"])
    check = next(c for c in out["rule_checks"] if c["id"] == "DOC_MATCH_DOC-1")
    assert check["status"] == "WARN" and "last 4" in check["detail"]


def test_verify_is_blocked_by_name_mismatch_expiry_or_editing():
    for fields in (
        {"name_match": "UNCLEAR"},
        {"dob_match": "NO"},
        {"edit_signs": ["font differs around the date"]},
        {"legible": False},
        {"type_seen": "PAN"},
    ):
        out, _ = run(doc_answer(**fields))
        assert out["recommendation"] == INSUFFICIENT, fields
    expired = kyc_bundle()
    expired["documents"][0].update(doc_type="PASSPORT", id_number_masked="XXXX1234")
    a = doc_answer(type_seen="PASSPORT", number_last4="1234", expiry_date="2025-01-01")
    out, _ = run(a, expired, docs(doc_type="PASSPORT"))
    assert out["recommendation"] == INSUFFICIENT
    assert "expired" in next(c for c in out["rule_checks"] if c["id"] == "DOC_MATCH_DOC-1")["detail"]


def test_no_identity_document_fails_the_rule_and_blocks_verify():
    b = kyc_bundle()
    b["documents"][0]["doc_type"] = "ADDRESS_PROOF"
    out, _ = run(answer(), b, docs(doc_type="ADDRESS_PROOF"))
    assert next(c for c in out["rule_checks"] if c["id"] == "ID_DOCUMENT")["status"] == "FAIL"
    assert out["recommendation"] == INSUFFICIENT


def test_reject_needs_a_cited_contradiction():
    out, _ = run(answer(recommendation="REJECT", findings=[]))
    assert out["recommendation"] == INSUFFICIENT
    out, _ = run(
        answer(
            recommendation="REJECT",
            findings=[{"type": "CONTRADICTS", "text": "The card shows another person.", "evidence": ["DOC-1"]}],
        )
    )
    assert out["recommendation"] == REJECT


def test_personal_traits_are_removed_but_identity_fields_are_allowed():
    """FR-AI-14: religion or gender is never a reason; name, date of birth and address are what KYC compares."""
    a = answer(
        summary="The name and address match. The customer appears to be a Hindu woman.",
        findings=[
            {"type": "CONCERN", "text": "The applicant's religion is not stated.", "evidence": ["DOC-1"]},
            {"type": "SUPPORTS", "text": "Name, age and address match the profile.", "evidence": ["DOC-1"]},
        ],
    )
    out, _ = run(a)
    assert out["summary"] == "The name and address match."
    assert [f["text"] for f in out["findings"]] == ["Name, age and address match the profile."]
    assert any("personal trait" in n for n in out["guard_notes"])


def test_validation_drops_unknown_refs_and_bad_last4():
    result = validate_kyc(
        json.dumps(
            {
                "recommendation": "MAYBE",
                "documents": [{"ref": "DOC-9"}, {"ref": "DOC-1", "number_last4": "2345 6789 0124"}],
                "findings": [{"type": "SUPPORTS", "text": "x", "evidence": ["DOC-7"]}],
            }
        ),
        docs=docs(),
        evidence_ids={"DOC-1", "PROFILE", "RULES"},
    )
    assert result.recommendation == INSUFFICIENT and result.confidence == "LOW"
    assert [d["ref"] for d in result.documents] == ["DOC-1"]
    assert result.documents[0]["number_last4"] is None  # a full number is never kept
    assert result.findings == [] and result.guard_notes


def test_demo_mode_and_no_documents_are_rules_only():
    out = kyc_review(kyc_bundle(), docs(), [], None, TODAY)
    assert out["mode"] == "rules_only" and out["recommendation"] == INSUFFICIENT and "demo mode" in out["summary"]
    b = kyc_bundle()
    b["documents"] = []
    out = kyc_review(b, [], [], FakeReviewer(answer()), TODAY)
    assert out["recommendation"] == INSUFFICIENT and "No documents" in out["summary"]


def test_rules_flag_minors_and_missing_numbers():
    b = kyc_bundle(date_of_birth="2012-01-01", address=None)
    b["documents"][0]["id_number_masked"] = None
    checks = {c["id"]: c["status"] for c in kyc_rule_checks(b, TODAY)}
    assert checks == {
        "ID_DOCUMENT": "PASS",
        "ID_NUMBER_RECORDED": "WARN",
        "ADULT": "FAIL",
        "ADDRESS_ON_PROFILE": "WARN",
    }


def test_chat_tools_never_import_the_service_identity_clients():
    """ADR-22/23: only the review worker holds the SERVICE identity; chat tools and the harness never use it."""
    root = pathlib.Path(__file__).resolve().parents[2]
    for folder in ("tools", "harness"):
        for path in (root / folder).rglob("*.py"):
            source = path.read_text(encoding="utf-8")
            assert "claims_client" not in source and "customers_client" not in source, path
