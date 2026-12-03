"""AI KYC review queue, run and persistence (FR-AI-16, ADR-23).

``kyc.document_uploaded`` events and admin re-runs upsert a ``kyc_review_requests`` row (debounced). The worker
drains it like the claim review queue and appends a ``kyc_reviews`` row. Advisory only: the KYC decision is the
admin's, in customer-service.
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
from app.models import KycReview, KycReviewRequest
from harness import audit

from . import customers_client
from .engine import LoadedDocument
from .kyc import kyc_review
from .service import LEASE_SECONDS, MAX_DOCUMENTS, MAX_TOTAL_BYTES, REVIEWER, SUPPORTED_MIME, _backoff, _error_code

log = logging.getLogger(__name__)

REVIEWABLE_KYC = ("NOT_STARTED", "PENDING", "REJECTED")
MAX_PASSAGES = 4
GUIDELINE_QUERIES = ("KYC identity document checks", "Aadhaar PAN passport driving licence verification")


def _now() -> datetime:
    return datetime.now(UTC)


def request_review(customer_id: uuid.UUID, trigger: str, *, delay_seconds: float, requested_by: str | None = None):
    due = _now() + timedelta(seconds=max(0.0, delay_seconds))
    stmt = insert(KycReviewRequest).values(
        customer_id=customer_id, trigger=trigger[:32], due_at=due, generation=1, attempts=0, requested_by=requested_by
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[KycReviewRequest.customer_id],
        set_={
            "trigger": stmt.excluded.trigger,
            "due_at": stmt.excluded.due_at,
            "requested_by": stmt.excluded.requested_by,
            "generation": KycReviewRequest.generation + 1,
            "attempts": 0,
            "last_error": None,
            "updated_at": _now(),
        },
    )
    db.session.execute(stmt)
    db.session.commit()


def process_next() -> bool:
    """Review the next due customer. Returns False when nothing was due."""
    now = _now()
    req = db.session.execute(
        select(KycReviewRequest)
        .where(KycReviewRequest.due_at <= now)
        .order_by(KycReviewRequest.due_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).scalar_one_or_none()
    if req is None:
        db.session.commit()
        return False
    customer_id, generation, trigger, attempts = req.customer_id, req.generation, req.trigger, req.attempts
    req.due_at = now + timedelta(seconds=LEASE_SECONDS)
    db.session.commit()
    same = (KycReviewRequest.customer_id == customer_id) & (KycReviewRequest.generation == generation)
    try:
        run_review(customer_id, trigger)
        db.session.execute(delete(KycReviewRequest).where(same))
        db.session.commit()
    except Exception as exc:  # noqa: BLE001 - every failure is retried, then recorded
        db.session.rollback()
        code = _error_code(exc)
        attempts += 1
        log.warning("KYC review failed", extra={"customer_id": str(customer_id), "error": code, "attempt": attempts})
        if attempts >= current_app.config["CLAIM_REVIEW_MAX_ATTEMPTS"]:
            _record_failure(customer_id, trigger, code)
            db.session.execute(delete(KycReviewRequest).where(same))
        else:
            db.session.execute(
                update(KycReviewRequest)
                .where(same)
                .values(attempts=attempts, last_error=code, due_at=_now() + timedelta(seconds=_backoff(attempts)))
            )
        db.session.commit()
    return True


def _load_documents(customer_id: uuid.UUID, metas: list[dict[str, Any]]) -> list[LoadedDocument]:
    docs: list[LoadedDocument] = []
    budget = MAX_TOTAL_BYTES
    for i, meta in enumerate(metas, start=1):
        doc = LoadedDocument(f"DOC-{i}", meta["id"], meta["doc_type"], meta["mime_type"], None)
        if i > MAX_DOCUMENTS:
            doc.skipped_reason = f"only the first {MAX_DOCUMENTS} documents are reviewed"
        elif meta["mime_type"] not in SUPPORTED_MIME:
            doc.skipped_reason = "unsupported file type"
        elif int(meta.get("size_bytes") or 0) > budget:
            doc.skipped_reason = "over the review size limit"
        else:
            doc.data = customers_client.get_document(customer_id, meta["id"])
            budget -= len(doc.data)
        docs.append(doc)
    return docs


def _guideline_passages() -> list[Any]:
    """Approved KYC guidelines: staff guides (UNDERWRITING_GUIDE, GENERAL category, no product); FAQs are left out."""
    retriever = current_app.extensions["agent_runtime"].retriever
    seen: dict[str, Any] = {}
    for query in GUIDELINE_QUERIES:
        for p in retriever.search(query, "ADMIN", top_k=MAX_PASSAGES).passages:
            if (
                not p.product_code
                and p.category == "GENERAL"
                and p.doc_type == "UNDERWRITING_GUIDE"
                and p.citation not in seen
            ):
                seen[p.citation] = p
    return list(seen.values())[:MAX_PASSAGES]


def run_review(customer_id: uuid.UUID, trigger: str) -> KycReview | None:
    """Fetch, review and store. ``None`` when the customer is gone or already verified."""
    started = time.perf_counter()
    bundle = customers_client.get_bundle(customer_id)
    if bundle is None or (bundle.get("customer") or {}).get("kyc_status") not in REVIEWABLE_KYC:
        log.info("KYC not reviewable; skipped", extra={"customer_id": str(customer_id)})
        return None
    docs = _load_documents(customer_id, bundle.get("documents") or [])
    runtime = current_app.extensions["agent_runtime"]
    provider = runtime.provider if runtime.mode == "live" else None
    values = kyc_review(bundle, docs, _guideline_passages(), provider, date.today())
    latency = int((time.perf_counter() - started) * 1000)
    row = KycReview(customer_id=customer_id, status="COMPLETED", trigger=trigger, latency_ms=latency, **values)
    db.session.add(row)
    db.session.flush()
    audit.record(
        user_id=REVIEWER,
        role="SERVICE",
        tool="kyc_review",
        args={"customer_id": str(customer_id), "recommendation": row.recommendation, "mode": row.mode},
        outcome="REVIEWED",
        latency_ms=latency,
    )
    return row


def _record_failure(customer_id: uuid.UUID, trigger: str, code: str) -> None:
    db.session.add(KycReview(customer_id=customer_id, status="FAILED", trigger=trigger, mode="none", error_code=code))
    audit.record(
        user_id=REVIEWER,
        role="SERVICE",
        tool="kyc_review",
        args={"customer_id": str(customer_id), "trigger": trigger, "error": code},
        outcome="REVIEW_FAILED",
    )


def reviews_for(customer_id: uuid.UUID) -> list[KycReview]:
    return list(
        db.session.execute(
            select(KycReview).where(KycReview.customer_id == customer_id).order_by(KycReview.created_at.desc())
        ).scalars()
    )


def pending_for(customer_id: uuid.UUID) -> KycReviewRequest | None:
    return db.session.get(KycReviewRequest, customer_id)
