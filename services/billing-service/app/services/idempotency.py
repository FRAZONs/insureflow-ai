"""Idempotency-Key handling (skill.md §5.5, FR-BIL-05).

A key is bound to (user, key) and to a SHA-256 of the endpoint scope plus the canonical
request body. Same key + same body replays the stored response; same key + different
body is 409 ``IDEMPOTENCY_KEY_REUSED``.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from insureflow_common.errors import AppError, Conflict, ValidationFailed

from ..extensions import db
from ..models import IdempotencyKey

HEADER = "Idempotency-Key"


@dataclass
class Outcome:
    """A stored or fresh result of an idempotent POST."""

    status: int
    body: dict[str, Any]
    replayed: bool = False
    headers: dict[str, str] = field(default_factory=dict)


def parse_key(raw: str | None) -> uuid.UUID:
    if raw is None or not raw.strip():
        raise ValidationFailed(
            "The Idempotency-Key header is required.",
            code="IDEMPOTENCY_KEY_REQUIRED",
            details=[{"field": HEADER, "issue": "missing"}],
        )
    try:
        return uuid.UUID(raw.strip())
    except ValueError as exc:
        raise ValidationFailed(
            "The Idempotency-Key header must be a UUID.",
            code="INVALID_IDEMPOTENCY_KEY",
            details=[{"field": HEADER, "issue": "must be a UUID"}],
        ) from exc


def request_hash(scope: str, data: dict[str, Any]) -> str:
    canonical = json.dumps(data, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(f"{scope}\n{canonical}".encode()).hexdigest()


def _replay(record: IdempotencyKey, req_hash: str) -> Outcome:
    if record.request_hash != req_hash:
        raise Conflict("This Idempotency-Key was already used with a different request.", code="IDEMPOTENCY_KEY_REUSED")
    if record.response_status is None:
        raise Conflict("A request with this Idempotency-Key is still in progress.", code="IDEMPOTENCY_KEY_IN_PROGRESS")
    body = record.response_body or {}
    if record.response_status >= 400:
        # Stored failure (e.g. 402 PAYMENT_DECLINED): raise it again through the shared envelope.
        raise AppError(
            body.get("message"), code=body.get("code"), details=body.get("details"), status=record.response_status
        )
    status = 200 if record.response_status == 201 else record.response_status
    return Outcome(status=status, body=body, replayed=True)


def find_replay(user_id: str, key: uuid.UUID, req_hash: str) -> Outcome | None:
    record = db.session.execute(
        select(IdempotencyKey).where(IdempotencyKey.user_id == user_id, IdempotencyKey.key == key)
    ).scalar_one_or_none()
    return _replay(record, req_hash) if record is not None else None


def reserve(user_id: str, key: uuid.UUID, req_hash: str) -> IdempotencyKey:
    """Insert the key row in the current transaction.

    A concurrent request with the same key blocks on the unique index until the first one
    commits, then gets an IntegrityError and is answered from the stored record.
    """
    record = IdempotencyKey(user_id=user_id, key=key, request_hash=req_hash)
    db.session.add(record)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        replay = find_replay(user_id, key, req_hash)
        if replay is None:  # pragma: no cover - the conflicting row vanished
            raise Conflict(
                "Concurrent request with the same Idempotency-Key.", code="IDEMPOTENCY_KEY_IN_PROGRESS"
            ) from None
        raise ReplayAvailable(replay) from None
    return record


class ReplayAvailable(Exception):  # internal control flow, not an error
    def __init__(self, outcome: Outcome):
        super().__init__("replay")
        self.outcome = outcome


def store(record: IdempotencyKey, status: int, body: dict[str, Any]) -> None:
    record.response_status = status
    record.response_body = json.loads(json.dumps(body, default=str))
