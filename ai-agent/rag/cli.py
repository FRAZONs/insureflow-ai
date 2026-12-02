"""``flask knowledge ...`` commands: ingest, list, withdraw."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

import click
from flask import Flask, current_app
from sqlalchemy import select

from app.extensions import db
from app.models import KnowledgeChunk, KnowledgeDocument

from .ingest import ingest_paths, withdraw


def register_cli(app: Flask) -> None:
    @app.cli.group("knowledge")
    def knowledge() -> None:
        """Manage the approved knowledge base used by search_knowledge_base."""

    @knowledge.command("ingest")
    @click.argument("paths", nargs=-1, required=True, type=click.Path(path_type=Path))
    @click.option("--dry-run", is_flag=True, help="Validate and chunk only; write nothing.")
    def ingest_cmd(paths: tuple[Path, ...], dry_run: bool) -> None:
        """Ingest approved .md/.txt documents (files or directories). Exits 1 if any document failed."""
        cfg = current_app.config
        embedder = current_app.extensions["agent_runtime"].retriever.embedder
        report = ingest_paths(
            list(paths),
            embedder,
            max_chars=cfg["RAG_CHUNK_CHARS"],
            overlap=cfg["RAG_CHUNK_OVERLAP_CHARS"],
            dry_run=dry_run,
        )
        for o in report.outcomes:
            click.echo(f"{o.status.upper():<10} {o.source}" + (f"  - {o.detail}" if o.detail else ""))
        counts = ", ".join(f"{n} {s}" for s, n in sorted(report.counts().items()))
        click.echo(f"Summary: {counts or 'nothing to do'}" + (" (dry run, nothing written)" if dry_run else ""))
        if not report.ok:
            click.echo("Ingestion FAILED for the documents marked FAILED above.", err=True)
            sys.exit(1)

    @knowledge.command("list")
    def list_cmd() -> None:
        """List ingested documents with their state today."""
        today = datetime.now(UTC).date()
        docs = list(
            db.session.execute(
                select(KnowledgeDocument).order_by(KnowledgeDocument.doc_key, KnowledgeDocument.effective_from)
            ).scalars()
        )
        for d in docs:
            newer = any(
                o.doc_key == d.doc_key and o.status == "ACTIVE" and d.effective_from < o.effective_from <= today
                for o in docs
            )
            if d.status != "ACTIVE":
                state = d.status
            elif d.effective_from > today:
                state = "SCHEDULED"
            elif d.effective_to and d.effective_to < today:
                state = "EXPIRED"
            else:
                state = "SUPERSEDED" if newer else "IN_FORCE"
            models = db.session.execute(
                select(KnowledgeChunk.embedding_model).where(KnowledgeChunk.document_id == d.id).distinct()
            ).scalars()
            vectors = ",".join(sorted(m or "none" for m in models))
            click.echo(
                f"{d.doc_key} v{d.version} [{state}] {d.doc_type} {d.category} scope={d.access_scope} "
                f"from={d.effective_from} to={d.effective_to or '-'} chunks={d.chunk_count} vectors={vectors} "
                f"source={d.source}"
            )
        click.echo(f"{len(docs)} document version(s).")

    @knowledge.command("withdraw")
    @click.argument("doc_key")
    @click.option("--version", default=None, help="Withdraw one version only (default: all versions).")
    def withdraw_cmd(doc_key: str, version: str | None) -> None:
        """Stop a document from being retrieved (kept for traceability, never deleted)."""
        n = withdraw(doc_key, version)
        click.echo(f"Withdrew {n} document version(s).")
        if n == 0:
            sys.exit(1)
