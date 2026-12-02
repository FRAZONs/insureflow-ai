"""Knowledge ingestion: validate -> chunk -> embed (optional) -> persist. Safe to re-run.

Rules:
* Every file is validated first. If any file is invalid, nothing is written and every problem is reported.
* ``(doc_key, version)`` is immutable: re-ingesting identical content is a no-op ("unchanged"), different
  content under an existing version is an error (bump the version instead).
* A newer version supersedes older ones automatically once its ``effective_from`` date is reached (decided at
  query time, so future-dated versions work).
* Each document is written in its own transaction. An embedding failure rolls back that document only and
  makes the run fail; it is never skipped silently.
* Unchanged documents whose chunks lack vectors for the configured embedding model are (re-)embedded.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from app.extensions import db
from app.models import KnowledgeChunk, KnowledgeDocument
from providers.base import ProviderError
from providers.embeddings import Embedder

from .chunking import Chunk, chunk_text
from .documents import DocumentError, ParsedDocument, discover, parse_file
from .vectors import pack

log = logging.getLogger(__name__)

CREATED, UNCHANGED, REEMBEDDED, FAILED, SKIPPED, VALID = (
    "created",
    "unchanged",
    "reembedded",
    "failed",
    "skipped",
    "valid",
)


@dataclass
class Outcome:
    source: str
    status: str
    detail: str = ""


@dataclass
class IngestReport:
    outcomes: list[Outcome] = field(default_factory=list)

    @property
    def failed(self) -> list[Outcome]:
        return [o for o in self.outcomes if o.status == FAILED]

    @property
    def ok(self) -> bool:
        return not self.failed

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for o in self.outcomes:
            out[o.status] = out.get(o.status, 0) + 1
        return out


def embedding_input(title: str, heading: str | None, text: str) -> str:
    return "\n".join(part for part in (title, heading, text) if part)


def _embed_chunks(embedder: Embedder, title: str, chunks: list[KnowledgeChunk] | list[Chunk]) -> list[bytes]:
    vectors = embedder.embed([embedding_input(title, c.heading, c.text) for c in chunks])
    return [pack(v) for v in vectors]


def _parse_all(paths: list[Path], report: IngestReport) -> list[ParsedDocument] | None:
    found = discover(paths)
    report.outcomes += [Outcome(src, SKIPPED, reason) for src, reason in found.skipped]
    errors: list[DocumentError] = list(found.errors)
    docs: list[ParsedDocument] = []
    for path, source in found.files:
        try:
            docs.append(parse_file(path, source))
        except DocumentError as exc:
            errors.append(exc)
    seen: dict[tuple[str, str], str] = {}
    for doc in docs:
        if doc.key in seen:
            errors.append(DocumentError(doc.source, [f"duplicates doc_key/version {doc.key} of {seen[doc.key]}"]))
        seen.setdefault(doc.key, doc.source)
    if not docs and not errors:
        errors.append(DocumentError("(input)", ["no documents found"]))
    if errors:
        report.outcomes += [Outcome(e.source, FAILED, "; ".join(e.problems)) for e in errors]
        return None
    return docs


def _ingest_one(doc: ParsedDocument, embedder: Embedder | None, max_chars: int, overlap: int) -> Outcome:
    meta = doc.meta
    existing = db.session.execute(
        select(KnowledgeDocument).where(
            KnowledgeDocument.doc_key == meta["doc_key"], KnowledgeDocument.version == meta["version"]
        )
    ).scalar_one_or_none()
    warn = ("; warnings: " + "; ".join(doc.warnings)) if doc.warnings else ""

    if existing is not None:
        if existing.content_sha256 != doc.sha256:
            return Outcome(
                doc.source,
                FAILED,
                f"{meta['doc_key']} version {meta['version']} was already ingested with different content; "
                "versions are immutable, so give the changed document a new version",
            )
        if embedder is None:
            return Outcome(doc.source, UNCHANGED, warn.lstrip("; "))
        stale = list(
            db.session.execute(
                select(KnowledgeChunk)
                .where(KnowledgeChunk.document_id == existing.id)
                .where((KnowledgeChunk.embedding_model.is_(None)) | (KnowledgeChunk.embedding_model != embedder.model))
                .order_by(KnowledgeChunk.ordinal)
            ).scalars()
        )
        if not stale:
            return Outcome(doc.source, UNCHANGED, warn.lstrip("; "))
        blobs = _embed_chunks(embedder, existing.title, stale)
        for chunk, blob in zip(stale, blobs, strict=True):
            chunk.embedding, chunk.embedding_model = blob, embedder.model
        db.session.commit()
        return Outcome(doc.source, REEMBEDDED, f"{len(stale)} chunk(s) embedded with {embedder.model}{warn}")

    chunks = chunk_text(doc.body, max_chars=max_chars, overlap=overlap)
    blobs: list[bytes | None] = _embed_chunks(embedder, meta["title"], chunks) if embedder else [None] * len(chunks)
    row = KnowledgeDocument(
        id=uuid.uuid4(),
        **meta,
        status="ACTIVE",
        source=doc.source[:300],
        content_sha256=doc.sha256,
        chunk_count=len(chunks),
    )
    db.session.add(row)
    db.session.flush()
    for chunk, blob in zip(chunks, blobs, strict=True):
        db.session.add(
            KnowledgeChunk(
                id=uuid.uuid4(),
                document_id=row.id,
                ordinal=chunk.ordinal,
                heading=chunk.heading,
                text=chunk.text,
                embedding=blob,
                embedding_model=embedder.model if embedder else None,
            )
        )
    db.session.commit()
    mode = f"embedded with {embedder.model}" if embedder else "lexical only (no embedding provider configured)"
    return Outcome(doc.source, CREATED, f"{len(chunks)} chunk(s), {mode}{warn}")


def ingest_paths(
    paths: list[Path],
    embedder: Embedder | None,
    *,
    max_chars: int = 1200,
    overlap: int = 150,
    dry_run: bool = False,
) -> IngestReport:
    report = IngestReport()
    docs = _parse_all(paths, report)
    if docs is None:
        return report
    if dry_run:
        for doc in docs:
            try:
                n = len(chunk_text(doc.body, max_chars=max_chars, overlap=overlap))
            except ValueError as exc:
                report.outcomes.append(Outcome(doc.source, FAILED, str(exc)))
                continue
            note = ("; warnings: " + "; ".join(doc.warnings)) if doc.warnings else ""
            report.outcomes.append(Outcome(doc.source, VALID, f"{doc.key[0]} v{doc.key[1]}: {n} chunk(s){note}"))
        return report
    for doc in docs:
        try:
            outcome = _ingest_one(doc, embedder, max_chars, overlap)
        except ProviderError as exc:
            db.session.rollback()
            outcome = Outcome(doc.source, FAILED, f"embedding failed ({exc}); nothing was written for this document")
        except ValueError as exc:
            db.session.rollback()
            outcome = Outcome(doc.source, FAILED, str(exc))
        if outcome.status == FAILED:
            db.session.rollback()
        log.info("knowledge ingest", extra={"source": outcome.source, "outcome": outcome.status})
        report.outcomes.append(outcome)
    return report


def withdraw(doc_key: str, version: str | None = None) -> int:
    """Withdraw a document (all versions, or one). Rows are kept for traceability but never retrieved again."""
    stmt = select(KnowledgeDocument).where(KnowledgeDocument.doc_key == doc_key, KnowledgeDocument.status == "ACTIVE")
    if version:
        stmt = stmt.where(KnowledgeDocument.version == version)
    rows = list(db.session.execute(stmt).scalars())
    now = datetime.now(UTC)
    for row in rows:
        row.status, row.withdrawn_at = "WITHDRAWN", now
    db.session.commit()
    return len(rows)
