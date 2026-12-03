"""Claim review queue, run and persistence (FR-AI-13).

Claim events and admin re-runs upsert a ``claim_review_requests`` row with a due time (debounced, so several
uploads in a row give one review). The worker takes due rows one at a time, runs the review and appends a
``claim_reviews`` row. A request whose ``generation`` changed while the review ran (a new document arrived) is
left in place, so the claim is reviewed again with the new document.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from flask import current_app
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert

from app.extensions import db
from app.models import ClaimReview, ClaimReviewRequest, KnowledgeDocument
from harness import audit
from insureflow_common.errors import AppError
from providers.base import ProviderError

from . import claims_client
from .engine import LoadedDocument, review
from .validation import InvalidModelOutput

log = logging.getLogger(__name__)

REVIEWABLE_STATUSES = ("SUBMITTED", "UNDER_REVIEW")
SUPPORTED_MIME = ("application/pdf", "image/png", "image/jpeg")
MAX_DOCUMENTS = 10
MAX_TOTAL_BYTES = 20 * 1024 * 1024
LEASE_SECONDS = 600
REVIEWER = "ai-agent"
MAX_PASSAGES = 6


def _now() -> datetime:
    return datetime.now(UTC)


# --------------------------------------------------------------------------- queue


def request_review(claim_id: uuid.UUID, trigger: str, *, delay_seconds: float, requested_by: str | None = None) -> None:
    """Upsert the pending review for a claim (idempotent; a later event pushes the due time back)."""
    due = _now() + timedelta(seconds=max(0.0, delay_seconds))
    stmt = insert(ClaimReviewRequest).values(
        claim_id=claim_id, trigger=trigger[:32], due_at=due, generation=1, attempts=0, requested_by=requested_by
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[ClaimReviewRequest.claim_id],
        set_={
            "trigger": stmt.excluded.trigger,
            "due_at": stmt.excluded.due_at,
            "requested_by": stmt.excluded.requested_by,
            "generation": ClaimReviewRequest.generation + 1,
            "attempts": 0,
            "last_error": None,
            "updated_at": _now(),
        },
    )
    db.session.execute(stmt)
    db.session.commit()


def _backoff(attempts: int) -> int:
    return min(30 * 2**attempts, 900)


def _error_code(exc: Exception) -> str:
    if isinstance(exc, AppError):
        return exc.code
    if isinstance(exc, ProviderError):
        return "PROVIDER_ERROR"
    if isinstance(exc, InvalidModelOutput):
        return "INVALID_MODEL_OUTPUT"
    return "REVIEW_FAILED"


def process_next() -> bool:
    """Review the next due claim. Returns False when nothing was due."""
    now = _now()
    req = db.session.execute(
        select(ClaimReviewRequest)
        .where(ClaimReviewRequest.due_at <= now)
        .order_by(ClaimReviewRequest.due_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).scalar_one_or_none()
    if req is None:
        db.session.commit()
        return False
    claim_id, generation, trigger, attempts = req.claim_id, req.generation, req.trigger, req.attempts
    req.due_at = now + timedelta(seconds=LEASE_SECONDS)  # lease: another worker will not pick it up meanwhile
    db.session.commit()
    same = (ClaimReviewRequest.claim_id == claim_id) & (ClaimReviewRequest.generation == generation)
    try:
        run_review(claim_id, trigger)
        db.session.execute(delete(ClaimReviewRequest).where(same))
        db.session.commit()
    except Exception as exc:  # noqa: BLE001 - every failure is retried, then recorded
        db.session.rollback()
        code = _error_code(exc)
        attempts += 1
        log.warning("claim review failed", extra={"claim_id": str(claim_id), "error": code, "attempt": attempts})
        if attempts >= current_app.config["CLAIM_REVIEW_MAX_ATTEMPTS"]:
            _record_failure(claim_id, trigger, code)
            db.session.execute(delete(ClaimReviewRequest).where(same))
        else:
            db.session.execute(
                update(ClaimReviewRequest)
                .where(same)
                .values(attempts=attempts, last_error=code, due_at=_now() + timedelta(seconds=_backoff(attempts)))
            )
        db.session.commit()
    return True


# --------------------------------------------------------------------------- review


def _load_documents(claim_id: uuid.UUID, metas: list[dict[str, Any]]) -> list[LoadedDocument]:
    docs: list[LoadedDocument] = []
    budget = MAX_TOTAL_BYTES
    for i, meta in enumerate(metas, start=1):
        doc = LoadedDocument(f"DOC-{i}", meta["id"], meta["document_type"], meta["mime_type"], None)
        if i > MAX_DOCUMENTS:
            doc.skipped_reason = f"only the first {MAX_DOCUMENTS} documents are reviewed"
        elif meta["mime_type"] not in SUPPORTED_MIME:
            doc.skipped_reason = "unsupported file type"
        elif int(meta.get("size_bytes") or 0) > budget:
            doc.skipped_reason = "over the review size limit"
        else:
            doc.data = claims_client.get_document(claim_id, meta["id"])
            budget -= len(doc.data)
        docs.append(doc)
    return docs


def relevant_passage(passage: Any, product_code: str | None, product_line: str | None) -> bool:
    """The claim's own product wording, or product-neutral guidance for its line or for all lines."""
    if passage.product_code:
        return passage.product_code == product_code
    return passage.category in {"GENERAL", product_line}


def _policy_passages(bundle: dict[str, Any]) -> list[Any]:
    """Approved wording for the claim's product (and general claims guidance), STAFF scope."""
    retriever = current_app.extensions["agent_runtime"].retriever
    policy = bundle.get("policy") or {}
    product, line = policy.get("product_code"), policy.get("product_line")
    claim_type = str(bundle["claim"].get("claim_type") or "").replace("_", " ").lower()
    queries = [f"{claim_type} cover", f"{claim_type} exclusions", "waiting period", "claim documents required"]
    seen: dict[str, Any] = {}
    for query in queries:
        for p in retriever.search(query, "ADMIN", top_k=MAX_PASSAGES).passages:
            if relevant_passage(p, product, line) and p.citation not in seen:
                seen[p.citation] = p
    return list(seen.values())[:MAX_PASSAGES]


def waiting_terms(bundle: dict[str, Any]) -> dict[str, Any] | None:
    """The illness waiting period from the product's policy wording in force on the policy start date.

    Read from the approved wording's front matter (``initial_waiting_days``), never from retrieved text. None when
    no wording in force then carries one: the rule is skipped rather than guessed.
    """
    policy = bundle.get("policy") or {}
    code, start = policy.get("product_code"), policy.get("start_date")
    if not code or not start:
        return None
    on = date.fromisoformat(start)
    row = db.session.execute(
        select(KnowledgeDocument)
        .where(
            KnowledgeDocument.product_code == code,
            KnowledgeDocument.doc_type == "POLICY_WORDING",
            KnowledgeDocument.status == "ACTIVE",
            KnowledgeDocument.initial_waiting_days.is_not(None),
            KnowledgeDocument.effective_from <= on,
            (KnowledgeDocument.effective_to.is_(None)) | (KnowledgeDocument.effective_to >= on),
        )
        .order_by(KnowledgeDocument.effective_from.desc(), KnowledgeDocument.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if row is None:
        return None
    return {"days": row.initial_waiting_days, "source": f"{row.title} v{row.version}"}


def run_review(claim_id: uuid.UUID, trigger: str) -> ClaimReview | None:
    """Fetch, review and store. ``None`` when the claim is gone or already decided (nothing to advise)."""
    started = time.perf_counter()
    bundle = claims_client.get_bundle(claim_id)
    if bundle is None or bundle["claim"]["status"] not in REVIEWABLE_STATUSES:
        log.info("claim not reviewable; skipped", extra={"claim_id": str(claim_id)})
        return None
    docs = _load_documents(claim_id, bundle.get("documents") or [])
    passages = _policy_passages(bundle)
    runtime = current_app.extensions["agent_runtime"]
    provider = runtime.provider if runtime.mode == "live" else None
    values = review(bundle, docs, passages, provider, waiting_terms(bundle))
    latency = int((time.perf_counter() - started) * 1000)
    row = ClaimReview(
        claim_id=claim_id,
        claim_number=bundle["claim"].get("claim_number"),
        claim_version=bundle["claim"].get("version"),
        status="COMPLETED",
        trigger=trigger,
        latency_ms=latency,
        currency=bundle["claim"]["claimed_amount"].get("currency", "INR"),
        **values,
    )
    db.session.add(row)
    db.session.flush()
    audit.record(
        user_id=REVIEWER,
        role="SERVICE",
        tool="claim_review",
        args={"claim_id": str(claim_id), "recommendation": row.recommendation, "mode": row.mode, "trigger": trigger},
        outcome="REVIEWED",
        latency_ms=latency,
    )  # commits the review row and its audit row together
    return row


def _record_failure(claim_id: uuid.UUID, trigger: str, code: str) -> None:
    db.session.add(ClaimReview(claim_id=claim_id, status="FAILED", trigger=trigger, mode="none", error_code=code))
    audit.record(
        user_id=REVIEWER,
        role="SERVICE",
        tool="claim_review",
        args={"claim_id": str(claim_id), "trigger": trigger, "error": code},
        outcome="REVIEW_FAILED",
    )


# --------------------------------------------------------------------------- reads (admin API)


def reviews_for(claim_id: uuid.UUID) -> list[ClaimReview]:
    return list(
        db.session.execute(
            select(ClaimReview).where(ClaimReview.claim_id == claim_id).order_by(ClaimReview.created_at.desc())
        ).scalars()
    )


def pending_for(claim_id: uuid.UUID) -> ClaimReviewRequest | None:
    return db.session.get(ClaimReviewRequest, claim_id)
