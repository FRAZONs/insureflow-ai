"""Flask CLI commands for operations."""

from __future__ import annotations

from flask import Flask, current_app

from insureflow_common.events import run_worker

from .config import EVENTS_QUEUE
from .events.handlers import ROUTING_KEYS, handle_event
from .models import OutboxEvent


def register_cli(app: Flask) -> None:
    @app.cli.command("worker")
    def worker() -> None:
        """Run the outbox relay and the billing-service.events consumer (needs RABBITMQ_URL)."""
        run_worker(
            current_app._get_current_object(),  # type: ignore[attr-defined]
            OutboxEvent,
            consumer={"queue": EVENTS_QUEUE, "routing_keys": list(ROUTING_KEYS), "handler": handle_event},
        )
