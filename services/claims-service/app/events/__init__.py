"""Event consumers for claims-service (queue ``claims-service.events``, ADR-08)."""

from __future__ import annotations

import logging
from typing import Any

from insureflow_common.events import handle_once

from ..extensions import db
from ..models import ProcessedEvent
from ..services import claims_service

log = logging.getLogger(__name__)

QUEUE = "claims-service.events"
PAYOUT_SUCCEEDED = "payout.succeeded"
ROUTING_KEYS = (PAYOUT_SUCCEEDED,)

_EFFECTS = {PAYOUT_SUCCEEDED: claims_service.apply_payout_succeeded}


def handle_event(envelope: dict[str, Any]) -> bool:
    """Apply an incoming event exactly once. Returns False for duplicates or ignored event types.

    Must run inside an app context (``run_worker`` provides one).
    """
    effect = _EFFECTS.get(envelope.get("event_type", ""))
    if effect is None:
        log.info("ignoring event", extra={"event_type": envelope.get("event_type")})
        return False
    applied = handle_once(db.session, ProcessedEvent, envelope, effect)
    if not applied:
        log.info("duplicate event skipped", extra={"event_id": envelope.get("event_id")})
    return applied


def consumer_config() -> dict[str, Any]:
    return {"queue": QUEUE, "routing_keys": list(ROUTING_KEYS), "handler": handle_event}
