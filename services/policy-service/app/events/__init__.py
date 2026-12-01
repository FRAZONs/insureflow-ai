"""Event consumer for queue ``policy-service.events`` (ARCHITECTURE.md §4.2, docs/CONTRACTS.md §4).

``handle_event`` is what the worker calls for every delivery. Each effect runs through
``handle_once`` so a redelivered event (same event_id) has its effect exactly once.
The ``apply_*`` effect functions are plain functions that tests call directly.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import date
from typing import Any

from insureflow_common.events import handle_once

from ..domain.policy_state import ACTIVE, PENDING_PAYMENT
from ..extensions import db
from ..models import Policy, PolicyEvent, ProcessedEvent
from ..services import policies_service

log = logging.getLogger(__name__)

QUEUE = "policy-service.events"
ROUTING_KEYS = ("payment.succeeded", "payment.failed", "payment.refunded")


def _load_policy(data: dict[str, Any]) -> Policy | None:
    try:
        policy_id = uuid.UUID(str(data.get("policy_id")))
    except ValueError:
        return None
    return db.session.get(Policy, policy_id)


def _record(policy_id: uuid.UUID, event_type: str, envelope: dict[str, Any], status: str | None = None) -> None:
    db.session.add(
        PolicyEvent(
            policy_id=policy_id,
            event_type=event_type,
            from_status=status,
            to_status=status,
            details={"event_id": envelope.get("event_id"), **(envelope.get("data") or {})},
        )
    )


def apply_payment_succeeded(envelope: dict[str, Any], today: date | None = None) -> None:
    """PENDING_PAYMENT -> ACTIVE with policy number and dates; emits policy.activated (FR-POL-06/10)."""
    data = envelope.get("data") or {}
    policy = _load_policy(data)
    if policy is None:
        log.warning("payment.succeeded for unknown policy", extra={"event_id": envelope.get("event_id")})
        return
    if policy.status == PENDING_PAYMENT:
        policies_service.activate(policy, data.get("payment_id"), today=today)
        return
    # Already active (duplicate payment) or no longer payable (e.g. cancelled): record, do not transition.
    kind = "PAYMENT_DUPLICATE" if policy.status == ACTIVE else "PAYMENT_FOR_NON_PAYABLE_POLICY"
    log.warning("payment.succeeded ignored", extra={"policy_status": policy.status, "kind": kind})
    _record(policy.id, kind, envelope, policy.status)


def apply_payment_failed(envelope: dict[str, Any]) -> None:
    """Record the failed attempt; the status stays unchanged."""
    policy = _load_policy(envelope.get("data") or {})
    if policy is not None:
        _record(policy.id, "PAYMENT_FAILED", envelope, policy.status)


def apply_payment_refunded(envelope: dict[str, Any]) -> None:
    """Record the refund against the (cancelled) policy."""
    policy = _load_policy(envelope.get("data") or {})
    if policy is not None:
        _record(policy.id, "PAYMENT_REFUNDED", envelope, policy.status)


EFFECTS: dict[str, Callable[[dict[str, Any]], None]] = {
    "payment.succeeded": apply_payment_succeeded,
    "payment.failed": apply_payment_failed,
    "payment.refunded": apply_payment_refunded,
}


def handle_event(envelope: dict[str, Any]) -> bool:
    """Dispatch one envelope. Returns True when an effect was applied, False for duplicates/unknown types."""
    effect = EFFECTS.get(envelope.get("event_type", ""))
    if effect is None:
        log.info("ignoring event type", extra={"event_type": envelope.get("event_type")})
        return False
    return handle_once(db.session, ProcessedEvent, envelope, effect)


def worker_consumer() -> dict[str, Any]:
    return {"queue": QUEUE, "routing_keys": list(ROUTING_KEYS), "handler": handle_event}
