"""Flask CLI commands for operations: the event worker and the expiry job."""

from __future__ import annotations

import click
from flask import Flask, current_app

from insureflow_common.events import run_worker

from .events import worker_consumer
from .models import OutboxEvent
from .services import policies_service


def register_cli(app: Flask) -> None:
    @app.cli.command("worker")
    def worker() -> None:
        """Run the outbox relay and the policy-service.events consumer (blocking)."""
        run_worker(current_app._get_current_object(), OutboxEvent, consumer=worker_consumer())

    @app.cli.command("expire-policies")
    def expire_policies() -> None:
        """Mark ACTIVE policies past end_date as EXPIRED (FR-POL-09, idempotent)."""
        count = policies_service.expire_due_policies()
        click.echo(f"expired {count} policies")
