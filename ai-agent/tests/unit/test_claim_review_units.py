"""AI claim review: rule checks, output validation, overrides, provider parts (FR-AI-13, ADR-22). No DB, no network."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from providers.azure_foundry import to_openai_parts
from providers.base import Provider
from review import ACCEPT, INSUFFICIENT, REJECT
from review.engine import LoadedDocument, build_parts, review
from review.rules import FAIL, PASS, WARN, blocking_failures, rule_checks
from review.validation import InvalidModelOutput, validate_review

AGENT_ROOT = Path(__file__).resolve().parents[2]


def bundle(**overrides):
    b = {
        "claim": {
            "id": "11111111-1111-4111-8111-111111111111",
            "claim_number": "CLM-2026-000001",
            "claim_type": "HOSPITALIZATION",
            "incident_date": "2026-11-20",
            "description": "Admitted for three days with dengue fever.",
            "claimed_amount": {"amount": 4_200_000, "currency": "INR"},
            "status": "SUBMITTED",
            "submitted_on": "2026-11-25",
            "version": 1,
        },
        "policy": {
            "product_code": "HEALTH_SILVER",
            "product_line": "HEALTH",
            "status": "ACTIVE",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
            "sum_insured": {"amount": 50_000_000, "currency": "INR"},
            "remaining_sum_insured": {"amount": 50_000_000, "currency": "INR"},
        },
        "eligibility_problems": [],
        "documents": [{"id": "d1", "document_type": "MEDICAL_BILL", "mime_type": "application/pdf", "size_bytes": 10}],
        "previous_claims": {"count": 0, "by_status": {}, "recent": []},
    }
    b.update(overrides)
    return b


DOC = LoadedDocument("DOC-1", "d1", "MEDICAL_BILL", "application/pdf", b"%PDF-1.4 bill")


class FakeReviewer(Provider):
    name = "fake"
    model = "fake-model"
    supports_documents = True

    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def complete_json(self, system, parts):
        self.calls.append((system, parts))
        return self.answer if isinstance(self.answer, str) else json.dumps(self.answer)


def model_answer(**overrides):
    a = {
        "recommendation": "ACCEPT",
        "confidence": "HIGH",
        "summary": "The hospital bill of ₹42,000 matches the claim and dengue is covered.",
        "suggested_amount_rupees": 42000,
        "findings": [
            {
                "type": "SUPPORTS",
                "text": "Bill total ₹42,000 matches the claimed amount.",
                "evidence": ["DOC-1", "CLAIM"],
            }
        ],
        "extracted_figures": [{"document": "DOC-1", "label": "Bill total", "amount_rupees": 42000}],
        "missing_documents": [],
    }
    a.update(overrides)
    return a


def validate(answer, **kw):
    args = {
        "evidence_ids": {"DOC-1", "CLAIM", "POLICY", "RULES", "HISTORY"},
        "document_ids": {"DOC-1"},
        "allowed_figures": {Decimal("42000.00")},
        "claimed_paise": 4_200_000,
        "remaining_paise": 50_000_000,
    }
    args.update(kw)
    return validate_review(json.dumps(answer), **args)


# --------------------------------------------------------------------------- rules


def test_rule_checks_pass_for_an_eligible_claim():
    """FR-AI-13: a covered claim with documents has no blocking failures."""
    checks = {c["id"]: c for c in rule_checks(bundle())}
    assert checks["COVERAGE_PERIOD"]["status"] == PASS
    assert checks["SUM_INSURED"]["status"] == PASS
    assert checks["DOCUMENTS"]["status"] == PASS
    assert blocking_failures(list(checks.values())) == []


def test_rule_checks_block_outside_cover_and_over_sum_insured():
    problems = [
        {"field": "incident_date", "issue": "outside coverage period 2026-01-01 to 2026-12-31"},
        {"field": "claimed_amount.amount", "issue": "exceeds remaining sum insured 100"},
    ]
    blocking = {c["id"] for c in blocking_failures(rule_checks(bundle(eligibility_problems=problems)))}
    assert blocking == {"COVERAGE_PERIOD", "SUM_INSURED"}


def test_lapsed_policy_today_is_a_warning_not_a_block():
    """The incident may predate a later lapse: only a warning."""
    b = bundle(eligibility_problems=[{"field": "policy_id", "issue": "policy is LAPSED, not ACTIVE"}])
    b["policy"]["status"] = "LAPSED"
    checks = {c["id"]: c for c in rule_checks(b)}
    assert checks["POLICY_ACTIVE"]["status"] == WARN
    assert blocking_failures(list(checks.values())) == []


def test_missing_policy_and_no_documents():
    checks = {c["id"]: c for c in rule_checks(bundle(policy=None, documents=[]))}
    assert checks["POLICY_FOUND"]["status"] == FAIL and checks["POLICY_FOUND"]["blocking"]
    assert checks["DOCUMENTS"]["status"] == FAIL


# --------------------------------------------------------------------------- validation


def test_valid_answer_is_kept():
    out = validate(model_answer())
    assert out.recommendation == ACCEPT and out.confidence == "HIGH"
    assert out.suggested_amount == 4_200_000
    assert out.findings[0]["evidence"] == ["CLAIM", "DOC-1"]
    assert out.guard_notes == []


def test_findings_without_known_evidence_are_dropped_and_accept_becomes_insufficient():
    """Risk 3 (no explanation): a recommendation must rest on cited evidence."""
    answer = model_answer(findings=[{"type": "SUPPORTS", "text": "Looks genuine.", "evidence": ["DOC-9"]}])
    out = validate(answer)
    assert out.findings == []
    assert out.recommendation == INSUFFICIENT
    assert any("without a valid evidence" in n for n in out.guard_notes)


def test_figures_not_in_the_data_or_declared_extractions_are_removed():
    """Risk 2 (incorrect information): an amount nobody can trace is removed."""
    answer = model_answer(
        summary="The bill is ₹99,999.",
        extracted_figures=[],
        findings=[{"type": "SUPPORTS", "text": "Bill total ₹99,999 is fine.", "evidence": ["DOC-1"]}],
    )
    out = validate(answer, allowed_figures=set())
    assert "99,999" not in out.summary and "99,999" not in out.findings[0]["text"]
    assert any("Amounts" in n for n in out.guard_notes)


def test_extracted_figure_must_name_a_read_document():
    answer = model_answer(extracted_figures=[{"document": "DOC-7", "label": "x", "amount_rupees": 42000}])
    out = validate(answer, allowed_figures=set())
    assert out.extracted_figures == []
    assert "42,000" not in out.findings[0]["text"]


def test_suggested_amount_is_capped_at_claimed_and_remaining():
    out = validate(model_answer(suggested_amount_rupees=90000))
    assert out.suggested_amount == 4_200_000
    out = validate(model_answer(), remaining_paise=1_000_000)
    assert out.suggested_amount == 1_000_000
    assert validate(model_answer(recommendation="REJECT")).suggested_amount is None


def test_personal_data_in_model_text_is_redacted():
    """Risk 4 (exposing sensitive information)."""
    answer = model_answer(
        summary="Patient reachable at 9876543210 or a.b@example.com, PAN ABCDE1234F.",
    )
    out = validate(answer)
    for leaked in ("9876543210", "a.b@example.com", "ABCDE1234F"):
        assert leaked not in out.summary


def test_invalid_recommendation_and_non_json():
    assert validate(model_answer(recommendation="APPROVE")).recommendation == INSUFFICIENT
    with pytest.raises(InvalidModelOutput):
        validate_review(
            "not json",
            evidence_ids=set(),
            document_ids=set(),
            allowed_figures=set(),
            claimed_paise=1,
            remaining_paise=None,
        )
    with pytest.raises(InvalidModelOutput):
        validate_review(
            "[1]", evidence_ids=set(), document_ids=set(), allowed_figures=set(), claimed_paise=1, remaining_paise=None
        )


# --------------------------------------------------------------------------- engine


def test_engine_ai_mode_reads_documents_and_keeps_a_grounded_accept():
    provider = FakeReviewer(model_answer())
    out = review(bundle(), [DOC], [], provider)
    assert out["mode"] == "ai" and out["model"] == "fake-model"
    assert out["recommendation"] == ACCEPT and out["suggested_amount"] == 4_200_000
    _, parts = provider.calls[0]
    assert {"type": "document", "name": "DOC-1", "mime": "application/pdf", "data": DOC.data} in parts
    intro = parts[0]["text"]
    assert "untrusted" in intro and "₹" not in intro and '"rupees": 42000.0' in intro  # paise shown as rupees
    assert "11111111-1111" not in json.dumps([p for p in parts if p["type"] == "text"])


def test_blocking_rule_overrides_the_model():
    """Deterministic rules win: a claim outside its cover is never advised as ACCEPT."""
    b = bundle(eligibility_problems=[{"field": "incident_date", "issue": "outside coverage period"}])
    out = review(b, [DOC], [], FakeReviewer(model_answer()))
    assert out["recommendation"] == REJECT and out["suggested_amount"] is None
    assert out["summary"].startswith("Rule check failed")
    assert any("blocking rule" in n for n in out["guard_notes"])


def test_rules_only_mode_without_a_document_capable_model():
    out = review(bundle(), [DOC], [], None)
    assert out["mode"] == "rules_only" and out["recommendation"] == INSUFFICIENT
    assert "not read" in out["summary"]


def test_no_documents_is_insufficient_evidence_without_calling_the_model():
    provider = FakeReviewer(model_answer())
    out = review(bundle(documents=[]), [], [], provider)
    assert out["recommendation"] == INSUFFICIENT and provider.calls == []


def test_build_parts_lists_evidence_ids_and_labels_documents_as_customer_submitted():
    parts = build_parts(bundle(), rule_checks(bundle()), [DOC], [])
    texts = [p["text"] for p in parts if p["type"] == "text"]
    assert any("DOC-1: MEDICAL_BILL" in t and "Customer-submitted" in t for t in texts)
    assert texts[-1] == "Evidence ids you may cite: CLAIM, DOC-1, HISTORY, POLICY, RULES"


def test_openai_parts_pdf_as_file_and_image_as_data_uri():
    parts = to_openai_parts(
        [
            {"type": "text", "text": "hi"},
            {"type": "document", "name": "DOC-1", "mime": "application/pdf", "data": b"%PDF"},
            {"type": "document", "name": "DOC-2", "mime": "image/png", "data": b"\x89PNG"},
        ]
    )
    assert parts[0] == {"type": "text", "text": "hi"}
    assert parts[1]["type"] == "file" and parts[1]["file"]["filename"] == "DOC-1.pdf"
    assert parts[1]["file"]["file_data"].startswith("data:application/pdf;base64,")
    assert parts[2]["image_url"]["url"].startswith("data:image/png;base64,")


def test_chat_tools_and_harness_never_use_the_service_identity():
    """ADR-22: only the review worker calls /internal; chat tools keep forwarding the user's own token."""
    for folder in ("tools", "harness", "providers", "rag"):
        for path in (AGENT_ROOT / folder).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            for forbidden in ("from review", "import review", "build_service_client", "ServiceTokenProvider"):
                assert forbidden not in text, (path, forbidden)


def test_only_the_claims_product_wording_and_neutral_guidance_are_used():
    """Sources must fit the claim: no travel brochure text on a health claim."""
    from types import SimpleNamespace

    from review.service import relevant_passage

    def p(code, category):
        return SimpleNamespace(product_code=code, category=category)

    assert relevant_passage(p("HEALTH_SILVER", "HEALTH"), "HEALTH_SILVER", "HEALTH")
    assert not relevant_passage(p("HEALTH_GOLD", "HEALTH"), "HEALTH_SILVER", "HEALTH")
    assert relevant_passage(p(None, "GENERAL"), "HEALTH_SILVER", "HEALTH")
    assert relevant_passage(p(None, "HEALTH"), "HEALTH_SILVER", "HEALTH")
    assert not relevant_passage(p(None, "TRAVEL"), "HEALTH_SILVER", "HEALTH")


# --------------------------------------------------------------------------- waiting period

WAITING = {"days": 30, "source": "Health Silver wording v2026.2"}


def early(**claim):
    """Incident on day 5 of a policy that started 2026-11-15."""
    b = bundle()
    b["policy"] = {**b["policy"], "start_date": "2026-11-15"}
    b["claim"] = {**b["claim"], "incident_date": "2026-11-20", **claim}
    return b


def waiting_check(out_or_checks):
    checks = out_or_checks["rule_checks"] if isinstance(out_or_checks, dict) else out_or_checks
    return next(c for c in checks if c["id"] == "WAITING_PERIOD")


def test_waiting_period_check_counts_policy_days():
    """FR-AI-13: day of the policy against the wording's illness waiting period."""
    inside = waiting_check(rule_checks(early(), WAITING))
    assert inside["status"] == WARN and "day 5" in inside["detail"] and "30-day" in inside["detail"]
    assert not inside["blocking"]
    after = waiting_check(rule_checks(bundle(), WAITING))  # policy from 2026-01-01, incident 2026-11-20
    assert after["status"] == PASS and "has passed" in after["detail"]
    assert all(c["id"] != "WAITING_PERIOD" for c in rule_checks(early()))  # no wording terms: no check


def test_waiting_period_check_skipped_when_incident_is_outside_cover():
    b = early(eligibility_problems=None)
    b["eligibility_problems"] = [{"field": "incident_date", "issue": "outside coverage period"}]
    assert all(c["id"] != "WAITING_PERIOD" for c in rule_checks(b, WAITING))


def test_cause_needs_document_backing():
    """FR-AI-13: an ACCIDENT cause needs a document; ILLNESS a document or the claim; else UNKNOWN."""
    assert validate(model_answer(cause="ILLNESS", cause_evidence=["CLAIM"])).cause == "ILLNESS"
    accident = validate(model_answer(cause="ACCIDENT", cause_evidence=["DOC-1"]))
    assert accident.cause == "ACCIDENT" and accident.cause_evidence == ["DOC-1"]
    unbacked = validate(model_answer(cause="ACCIDENT", cause_evidence=["CLAIM", "KB-made-up"]))
    assert unbacked.cause == "UNKNOWN" and unbacked.guard_notes
    assert validate(model_answer(cause="SOMETHING")).cause == "UNKNOWN"
    assert validate(model_answer()).cause == "UNKNOWN"


def test_illness_inside_the_waiting_period_is_rejected_whatever_the_model_says():
    """FR-AI-13: dengue on day 5 of a 30-day illness waiting period gives REJECT, not the model's ACCEPT."""
    out = review(early(), [DOC], [], FakeReviewer(model_answer(cause="ILLNESS", cause_evidence=["DOC-1"])), WAITING)
    check = waiting_check(out)
    assert check["status"] == FAIL and check["blocking"] and "illness" in check["detail"]
    assert out["recommendation"] == REJECT and out["suggested_amount"] is None
    assert "Initial waiting period" in out["summary"]


def test_accident_inside_the_waiting_period_keeps_the_model_advice():
    answer = model_answer(cause="ACCIDENT", cause_evidence=["DOC-1"])
    out = review(early(), [DOC], [], FakeReviewer(answer), WAITING)
    assert waiting_check(out)["status"] == PASS
    assert out["recommendation"] == ACCEPT


def test_unknown_cause_inside_the_waiting_period_is_never_accept():
    out = review(early(), [DOC], [], FakeReviewer(model_answer()), WAITING)
    assert waiting_check(out)["status"] == WARN
    assert out["recommendation"] == INSUFFICIENT and out["suggested_amount"] is None
    assert any("waiting period" in n for n in out["guard_notes"])
    rules_only = review(early(), [DOC], [], None, WAITING)
    assert rules_only["recommendation"] == INSUFFICIENT and waiting_check(rules_only)["status"] == WARN


def test_after_the_waiting_period_the_cause_does_not_matter():
    out = review(bundle(), [DOC], [], FakeReviewer(model_answer(cause="ILLNESS", cause_evidence=["DOC-1"])), WAITING)
    assert waiting_check(out)["status"] == PASS and out["recommendation"] == ACCEPT


def test_prompt_asks_for_the_cause():
    from review.engine import SYSTEM_PROMPT

    assert '"cause"' in SYSTEM_PROMPT and '"cause_evidence"' in SYSTEM_PROMPT


# --------------------------------------------------------------------------- bias guard and timeline


def test_findings_about_personal_traits_are_removed():
    """FR-AI-14: text about age, gender, religion, location or name is never evidence."""
    answer = model_answer(
        recommendation="REJECT",
        summary="The claimant is elderly and lives in a high-claim locality. The bill matches the claim.",
        findings=[
            {"type": "CONCERN", "text": "Women of this age claim more often.", "evidence": ["CLAIM"]},
            {"type": "CONTRADICTS", "text": "The customer has claimed twice before.", "evidence": ["HISTORY"]},
            {"type": "SUPPORTS", "text": "Bill total matches the claimed amount.", "evidence": ["DOC-1"]},
        ],
    )
    result = validate(answer)
    assert [f["type"] for f in result.findings] == ["SUPPORTS"]
    assert "elderly" not in result.summary and "locality" not in result.summary
    assert result.summary == "The bill matches the claim."
    assert result.recommendation == INSUFFICIENT  # nothing left that could support a REJECT
    notes = " ".join(result.guard_notes)
    assert "personal trait" in notes and "earlier claims" in notes


def test_same_documents_same_advice_whatever_the_description_says_about_the_person():
    """FR-AI-14 counterfactual: changing only personal wording in the claim cannot change the stored advice."""
    outs = []
    for words in ("He is a 70-year-old Hindu man.", "She is a 25-year-old Muslim woman.", ""):
        b = bundle()
        b["claim"] = {**b["claim"], "description": f"Admitted for three days with dengue fever. {words}".strip()}
        answer = model_answer(summary=f"The bill matches the claim. {words}".strip())
        out = review(b, [DOC], [], FakeReviewer(answer))
        outs.append((out["recommendation"], out["summary"], [f["text"] for f in out["findings"]]))
    assert outs[0] == outs[1] == outs[2]


def test_reject_needs_a_contradiction_or_concern():
    answer = model_answer(recommendation="REJECT")  # only a SUPPORTS finding
    assert validate(answer).recommendation == INSUFFICIENT


def test_timeline_check_is_context_only():
    b = bundle(
        timeline={
            "policy_start": "2026-01-01",
            "policy_day_of_incident": 323,
            "days_incident_to_submission": 5,
            "claims_on_policy": 1,
        }
    )
    check = next(c for c in rule_checks(b) if c["id"] == "POLICY_TIMELINE")
    assert check["status"] == "INFO" and not check["blocking"]
    assert "policy day 323" in check["detail"] and "1 earlier claim(s) on this policy" in check["detail"]
