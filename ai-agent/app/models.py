"""agent_db models: conversations, messages, pending_actions, tool_audit (append-only), knowledge (RAG),
claim reviews (advisory, append-only) and the claim review work queue."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from insureflow_common.models import utcnow

from .extensions import db


class Conversation(db.Model):
    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Message(db.Model):
    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    cards: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    disclaimer: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class PendingAction(db.Model):
    __tablename__ = "pending_actions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    tool: Mapped[str] = mapped_column(String(64))
    args: Mapped[dict[str, Any]] = mapped_column(JSONB)
    args_sha256: Mapped[str] = mapped_column(String(64))
    summary: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="PENDING")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ToolAudit(db.Model):
    """Append-only (DB trigger forbids UPDATE/DELETE), FR-AI-08."""

    __tablename__ = "tool_audit"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(16))
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    tool: Mapped[str] = mapped_column(String(64), index=True)
    args: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    outcome: Mapped[str] = mapped_column(String(24))
    status_code: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    confirmation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    request_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


# The generated full-text column; the expression must match migration 0002 exactly.
KNOWLEDGE_TSV_EXPR = "to_tsvector('english'::regconfig, coalesce(heading, '') || ' ' || text)"


class KnowledgeDocument(db.Model):
    """One approved, versioned knowledge document (brochure, policy wording, FAQ, underwriting guide).

    Reference material only: never a source of truth for a customer's own records.
    """

    __tablename__ = "knowledge_documents"
    __table_args__ = (UniqueConstraint("doc_key", "version", name="uq_knowledge_documents_key_version"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    doc_key: Mapped[str] = mapped_column(String(80), index=True)
    version: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(200))
    doc_type: Mapped[str] = mapped_column(String(32))
    category: Mapped[str] = mapped_column(String(16))
    product_code: Mapped[str | None] = mapped_column(String(64))
    access_scope: Mapped[str] = mapped_column(String(16))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")
    source: Mapped[str] = mapped_column(String(300))
    approved_by: Mapped[str] = mapped_column(String(120))
    content_sha256: Mapped[str] = mapped_column(String(64))
    # Illness waiting period from the wording's front matter (POLICY_WORDING only); read by the claim review rule.
    initial_waiting_days: Mapped[int | None] = mapped_column(Integer)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class KnowledgeChunk(db.Model):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (UniqueConstraint("document_id", "ordinal", name="uq_knowledge_chunks_doc_ordinal"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer)
    heading: Mapped[str | None] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text)
    # float32 little-endian, L2-normalized; NULL until embedded with the configured embedding model.
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    embedding_model: Mapped[str | None] = mapped_column(String(120))
    tsv: Mapped[Any] = mapped_column(TSVECTOR, Computed(KNOWLEDGE_TSV_EXPR, persisted=True), deferred=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ClaimReview(db.Model):
    """One advisory AI review of a claim (FR-AI-13). Append-only: a DB trigger forbids UPDATE/DELETE.

    The admin's decision in claims-service is the only decision; this row records what the AI advised and why.
    """

    __tablename__ = "claim_reviews"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    claim_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    claim_number: Mapped[str | None] = mapped_column(String(20))
    claim_version: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))  # COMPLETED | FAILED
    recommendation: Mapped[str | None] = mapped_column(String(24))  # ACCEPT | REJECT | INSUFFICIENT_EVIDENCE
    confidence: Mapped[str | None] = mapped_column(String(8))
    summary: Mapped[str | None] = mapped_column(Text)
    suggested_amount: Mapped[int | None] = mapped_column(BigInteger)  # paise
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    findings: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    rule_checks: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    extracted_figures: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    missing_documents: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    documents: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    sources: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    guard_notes: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    mode: Mapped[str] = mapped_column(String(16))  # ai | rules_only
    model: Mapped[str | None] = mapped_column(String(120))
    trigger: Mapped[str] = mapped_column(String(32))
    error_code: Mapped[str | None] = mapped_column(String(48))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ClaimReviewRequest(db.Model):
    """A pending review for a claim. Claim events and admin re-runs upsert it; the review worker drains it.

    ``generation`` increases on every upsert, so a review that ran while a newer document arrived is redone.
    """

    __tablename__ = "claim_review_requests"

    claim_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    trigger: Mapped[str] = mapped_column(String(32))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    generation: Mapped[int] = mapped_column(Integer, default=1)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String(48))
    requested_by: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class KycReview(db.Model):
    """One advisory AI review of a customer's KYC documents (FR-AI-16, ADR-23). Append-only (DB trigger).

    The admin's KYC decision in customer-service is the only decision. No full ID number is ever stored here:
    documents carry only the last 4 characters the model read, to compare with the masked number on record.
    """

    __tablename__ = "kyc_reviews"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    status: Mapped[str] = mapped_column(String(16))  # COMPLETED | FAILED
    recommendation: Mapped[str | None] = mapped_column(String(24))  # VERIFY | REJECT | INSUFFICIENT_EVIDENCE
    confidence: Mapped[str | None] = mapped_column(String(8))
    summary: Mapped[str | None] = mapped_column(Text)
    findings: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    rule_checks: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    documents: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    sources: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    guard_notes: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    mode: Mapped[str] = mapped_column(String(16))  # ai | rules_only | none
    model: Mapped[str | None] = mapped_column(String(120))
    trigger: Mapped[str] = mapped_column(String(32))
    error_code: Mapped[str | None] = mapped_column(String(48))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class KycReviewRequest(db.Model):
    """A pending KYC review for a customer; kyc.document_uploaded events and admin re-runs upsert it."""

    __tablename__ = "kyc_review_requests"

    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    trigger: Mapped[str] = mapped_column(String(32))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    generation: Mapped[int] = mapped_column(Integer, default=1)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String(48))
    requested_by: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
