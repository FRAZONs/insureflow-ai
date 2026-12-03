"""``flask claim-review ...``: the review worker (event consumer + queue drain) and a one-off review command."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from typing import Any

import click
from flask import Flask, current_app

from . import service

log = logging.getLogger(__name__)

QUEUE = "ai-agent.events"
ROUTING_KEYS = ("claim.submitted", "claim.updated", "claim.document_uploaded")


def handle_event(envelope: dict[str, Any]) -> bool:
    """Schedule a (debounced) review for the claim in the event. Idempotent: a replay only moves the due time."""
    event_type = envelope.get("event_type")
    if event_type not in ROUTING_KEYS:
        return False
    try:
        claim_id = uuid.UUID(str((envelope.get("data") or {}).get("claim_id")))
    except ValueError:
        log.warning("claim event without a valid claim_id", extra={"event_id": envelope.get("event_id")})
        return False
    service.request_review(claim_id, str(event_type), delay_seconds=current_app.config["CLAIM_REVIEW_DEBOUNCE_SECONDS"])
    return True


def run_review_worker(app: Flask) -> None:  # pragma: no cover - long-running loop, exercised live
    from insureflow_common.events import run_consumer

    url = app.config.get("RABBITMQ_URL")
    if not url:
        raise RuntimeError("RABBITMQ_URL is required for the claim review worker")

    def _wrapped(envelope: dict[str, Any]) -> None:
        with app.app_context():
            handle_event(envelope)

    threading.Thread(
        target=run_consumer,
        args=(url, app.config["EVENT_EXCHANGE"], QUEUE, list(ROUTING_KEYS), _wrapped),
        daemon=True,
    ).start()
    log.info("claim review worker started", extra={"mode": app.extensions["agent_runtime"].mode})
    while True:
        try:
            with app.app_context():
                while service.process_next():
                    pass
        except Exception:
            log.exception("claim review loop iteration failed")
            time.sleep(5)
        time.sleep(app.config["CLAIM_REVIEW_POLL_SECONDS"])


def register_cli(app: Flask) -> None:
    @app.cli.group("claim-review")
    def claim_review() -> None:
        """AI claim review (advisory; the admin decides)."""

    @claim_review.command("worker")
    def worker_cmd() -> None:
        """Consume claim events and review claims (needs the ai-agent service identity)."""
        run_review_worker(current_app._get_current_object())  # type: ignore[attr-defined]

    @claim_review.command("run")
    @click.argument("claim_id", type=click.UUID)
    def run_cmd(claim_id: uuid.UUID) -> None:
        """Review one claim now and print the recommendation."""
        row = service.run_review(claim_id, "manual")
        if row is None:
            click.echo("Claim not found or already decided; nothing reviewed.")
            return
        click.echo(f"{row.recommendation} ({row.confidence}, mode {row.mode}): {row.summary}")
