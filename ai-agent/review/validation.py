"""Validate the model's review JSON: schema, evidence references, figure grounding, amount caps, redaction.

Pure functions. Everything the model wrote is untrusted: a finding without a known evidence reference is dropped,
a currency figure not found in the claim data, the policy wording or a declared document extraction is removed,
and a recommendation without an evidence-backed finding becomes INSUFFICIENT_EVIDENCE.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from harness.guard import ground_text
from insureflow_common.log import redact

from . import ACCEPT, INSUFFICIENT, RECOMMENDATIONS, REJECT
from .fairness import history_only, protected_terms, strip_protected_sentences

CONFIDENCE = ("LOW", "MEDIUM", "HIGH")
FINDING_TYPES = ("SUPPORTS", "CONTRADICTS", "MISSING", "CONCERN")
MAX_FINDINGS = 12
MAX_FINDING_CHARS = 500
MAX_SUMMARY_CHARS = 800
MAX_FIGURES = 20
MAX_MISSING = 8
CAUSES = ("ACCIDENT", "ILLNESS", "UNKNOWN")

_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")


class InvalidModelOutput(Exception):
    """The model did not return a JSON object."""


@dataclass
class ValidatedReview:
    recommendation: str
    confidence: str
    summary: str
    suggested_amount: int | None  # paise
    findings: list[dict[str, Any]] = field(default_factory=list)
    extracted_figures: list[dict[str, Any]] = field(default_factory=list)
    missing_documents: list[str] = field(default_factory=list)
    guard_notes: list[str] = field(default_factory=list)
    cause: str = "UNKNOWN"
    cause_evidence: list[str] = field(default_factory=list)


def clean_text(value: Any, limit: int) -> str:
    """Redact personal data patterns (email, phone, long numbers, PAN) and raw identifiers; trim."""
    text = " ".join(str(value or "").split())[:limit]
    text = _UUID.sub("[id removed]", text)
    return _PAN.sub("[ID]", redact(text))


def _rupees(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None
    return amount if amount >= 0 else None


def validate_review(
    raw: str,
    *,
    evidence_ids: set[str],
    document_ids: set[str],
    allowed_figures: set[Decimal],
    claimed_paise: int,
    remaining_paise: int | None,
) -> ValidatedReview:
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise InvalidModelOutput("not JSON") from exc
    if not isinstance(data, dict):
        raise InvalidModelOutput("not a JSON object")
    notes: list[str] = []

    # Figures the model read from a document must name that document; only then may the text quote them.
    figures: list[dict[str, Any]] = []
    for item in data.get("extracted_figures") or []:
        if not isinstance(item, dict) or len(figures) >= MAX_FIGURES:
            continue
        amount = _rupees(item.get("amount_rupees"))
        doc = str(item.get("document") or "")
        if amount is None or doc not in document_ids:
            continue
        figures.append({"document": doc, "label": clean_text(item.get("label"), 120), "amount_rupees": float(amount)})
    allowed = set(allowed_figures) | {Decimal(str(f["amount_rupees"])).quantize(Decimal("0.01")) for f in figures}

    findings: list[dict[str, Any]] = []
    dropped = 0
    biased: set[str] = set()
    history_based = 0
    ungrounded = False
    for item in data.get("findings") or []:
        if not isinstance(item, dict) or len(findings) >= MAX_FINDINGS:
            continue
        kind = str(item.get("type") or "").upper()
        evidence = [str(e) for e in (item.get("evidence") or []) if str(e) in evidence_ids]
        text = clean_text(item.get("text"), MAX_FINDING_CHARS)
        if kind not in FINDING_TYPES or not evidence or not text:
            dropped += 1
            continue
        terms = protected_terms(text)
        if terms:  # a personal trait is never evidence (bias guard)
            biased.update(terms)
            continue
        if kind in ("CONTRADICTS", "CONCERN") and history_only(evidence):
            history_based += 1
            continue
        text, changed = ground_text(text, allowed)
        ungrounded = ungrounded or changed
        findings.append({"type": kind, "text": text, "evidence": sorted(set(evidence))})
    if dropped:
        notes.append(f"{dropped} finding(s) without a valid evidence reference were removed.")
    if history_based:
        notes.append(f"{history_based} concern(s) based only on earlier claims were removed: claim history is context.")

    summary, changed = ground_text(clean_text(data.get("summary"), MAX_SUMMARY_CHARS), allowed)
    summary_terms = protected_terms(summary)
    if summary_terms:
        biased.update(summary_terms)
        summary, _ = strip_protected_sentences(summary)
        summary = summary or "The summary referred to a personal trait and was removed; see the findings."
    if biased:
        notes.append(
            "Text that referred to a personal trait (" + ", ".join(sorted(biased)) + ") was removed: "
            "personal traits are never a reason."
        )
    if ungrounded or changed:
        notes.append("Amounts that did not match the claim, the policy wording or a cited document were removed.")

    recommendation = str(data.get("recommendation") or "").upper()
    if recommendation not in RECOMMENDATIONS:
        notes.append("The model returned no valid recommendation.")
        recommendation = INSUFFICIENT
    if recommendation != INSUFFICIENT and not any(f["type"] != "MISSING" for f in findings):
        notes.append(f"{recommendation} was not supported by any evidence-backed finding.")
        recommendation = INSUFFICIENT
    if recommendation == REJECT and not any(f["type"] in ("CONTRADICTS", "CONCERN") for f in findings):
        notes.append("REJECT needs a contradiction or concern backed by the documents, the claim or the wording.")
        recommendation = INSUFFICIENT
    confidence = str(data.get("confidence") or "").upper()
    if confidence not in CONFIDENCE:
        confidence = "LOW"

    suggested: int | None = None
    if recommendation == ACCEPT:
        cap = claimed_paise if remaining_paise is None else min(claimed_paise, remaining_paise)
        rupees = _rupees(data.get("suggested_amount_rupees"))
        if rupees is not None and rupees > 0:
            suggested = int(rupees * 100)
            if suggested > cap:
                notes.append("The suggested amount was above the claimed amount or remaining sum insured; capped.")
                suggested = cap

    # The cause drives the waiting-period rule. ACCIDENT must be shown by a document: the customer's own
    # description alone cannot lift an illness waiting period. ILLNESS may also rest on the description.
    cause = str(data.get("cause") or "").upper()
    cause_evidence = sorted({str(e) for e in (data.get("cause_evidence") or []) if str(e) in evidence_ids})
    has_document = any(e in document_ids for e in cause_evidence)
    if (
        cause not in CAUSES
        or (cause == "ACCIDENT" and not has_document)
        or (cause == "ILLNESS" and not (has_document or "CLAIM" in cause_evidence))
    ):
        if cause in ("ACCIDENT", "ILLNESS"):
            notes.append(f"The cause {cause} was not backed by a document, so it is treated as UNKNOWN.")
        cause, cause_evidence = "UNKNOWN", []

    missing = [clean_text(m, 120) for m in (data.get("missing_documents") or []) if isinstance(m, str) and m.strip()]
    return ValidatedReview(
        recommendation=recommendation,
        confidence=confidence,
        summary=summary,
        suggested_amount=suggested,
        findings=findings,
        extracted_figures=figures,
        missing_documents=missing[:MAX_MISSING],
        guard_notes=notes,
        cause=cause,
        cause_evidence=cause_evidence,
    )
