"""Flask CLI commands for operations."""

from __future__ import annotations

import click
from flask import Flask, current_app

from insureflow_common.events import run_worker
from insureflow_common.storage import get_storage

from .models import OutboxEvent


def register_cli(app: Flask) -> None:
    @app.cli.command("worker")
    def worker() -> None:
        """Run the outbox relay: publishes kyc.document_uploaded (needs RABBITMQ_URL; ADR-23)."""
        run_worker(current_app._get_current_object(), OutboxEvent)

    @app.cli.command("storage-check")
    def storage_check() -> None:
        """Write, read back and delete a probe file in the configured document storage."""
        storage = get_storage(current_app)
        key = storage.save(b"%PDF-probe", "application/pdf", prefix="healthcheck")
        ok = storage.load(key) == b"%PDF-probe"
        storage.delete(key)
        click.echo(f"storage {current_app.config.get('STORAGE_BACKEND')}: {'ok' if ok else 'MISMATCH'}")
        if not ok:
            raise SystemExit(1)
