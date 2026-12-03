"""``flask claim-review ...``: the review worker (event consumer + queue drain) and a one-off review command."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from typing import Any

import click
from flask import Flask, current_app

from . import kyc_service, service

log = logging.getLogger(__name__)

QUEUE = "ai-agent.events"
CLAIM_KEYS = ("claim.submitted", "claim.updated", "claim.document_uploaded")
KYC_KEYS = ("kyc.document_uploaded",)  # FR-AI-16, ADR-23
ROUTING_KEYS = CLAIM_KEYS + KYC_KEYS


def handle_event(envelope: dict[str, Any]) -> bool:
    """Schedule a (debounced) claim or KYC review. Idempotent: a replay only moves the due time."""
    event_type = envelope.get("event_type")
    if event_type in KYC_KEYS:
        try:
            customer_id = uuid.UUID(str((envelope.get("data") or {}).get("customer_id")))
        except ValueError:
            log.warning("KYC event without a valid customer_id", extra={"event_id": envelope.get("event_id")})
            return False
        kyc_service.request_review(
            customer_id, str(event_type), delay_seconds=current_app.config["KYC_REVIEW_DEBOUNCE_SECONDS"]
        )
        return True
    if event_type not in CLAIM_KEYS:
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
                while service.process_next() | kyc_service.process_next():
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

    @claim_review.command("kyc")
    @click.argument("customer_id", type=click.UUID)
    def kyc_cmd(customer_id: uuid.UUID) -> None:
        """Review one customer's KYC documents now and print the recommendation (FR-AI-16)."""
        row = kyc_service.run_review(customer_id, "manual")
        if row is None:
            click.echo("Customer not found or already verified; nothing reviewed.")
            return
        click.echo(f"{row.recommendation} ({row.confidence}, mode {row.mode}): {row.summary}")

    @claim_review.command("run")
    @click.argument("claim_id", type=click.UUID)
    def run_cmd(claim_id: uuid.UUID) -> None:
        """Review one claim now and print the recommendation."""
        row = service.run_review(claim_id, "manual")
        if row is None:
            click.echo("Claim not found or already decided; nothing reviewed.")
            return
        click.echo(f"{row.recommendation} ({row.confidence}, mode {row.mode}): {row.summary}")
