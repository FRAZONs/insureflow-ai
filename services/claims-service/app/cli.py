"""Flask CLI commands for operations."""

from __future__ import annotations

from flask import Flask, current_app

from insureflow_common.events import run_worker

from .events import consumer_config
from .models import OutboxEvent


def register_cli(app: Flask) -> None:
    @app.cli.command("worker")
    def worker() -> None:
        """Run the outbox relay and the ``claims-service.events`` consumer (needs RABBITMQ_URL)."""
        run_worker(current_app._get_current_object(), OutboxEvent, consumer=consumer_config())
