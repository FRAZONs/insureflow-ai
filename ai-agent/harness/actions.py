"""Confirm / reject of pending actions (FR-AI-04): owner-only, unexpired, single use, stored args executed exactly."""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from app import store
from app.extensions import db
from app.models import Conversation
from insureflow_common.auth import Principal
from insureflow_common.errors import AppError, Conflict, Forbidden

from . import audit, confirmations
from .executor import Executor
from .registry import Registry
from .types import CONFIRM, ToolContext, ToolResult

log = logging.getLogger(__name__)


def _audit(principal: Principal, row, outcome: str, **kw: Any) -> None:
    spec_args = row.args if isinstance(row.args, dict) else {}
    audit.record(
        user_id=principal.sub,
        role=principal.role,
        tool=row.tool,
        args=spec_args,
        outcome=outcome,
        conversation_id=row.conversation_id,
        confirmation_id=row.id,
        **kw,
    )


def confirm(principal: Principal, action_id: uuid.UUID, registry: Registry, executor: Executor, request_id: str | None):
    row = confirmations.get_owned(action_id, principal.sub)
    spec = registry.get(row.tool)
    if spec is None or spec.tier != CONFIRM or principal.role not in spec.roles:
        _audit(principal, row, "DENIED_CONFIRM")
        raise Forbidden("This action is not permitted for your account.")
    try:
        confirmations.claim(row)
    except AppError as exc:
        outcome = {
            "ACTION_EXPIRED": "EXPIRED",
            "ACTION_ALREADY_USED": "REPLAY",
            "ACTION_ARGS_MISMATCH": "TAMPERED",
        }.get(exc.code, "ERROR")
        _audit(principal, row, outcome)
        raise
    ctx = ToolContext(principal.sub, principal.role, principal.token, executor, request_id)
    started = time.perf_counter()
    try:
        result = spec.run(ctx, row.args)
    except Exception:
        log.exception("confirmed tool crashed", extra={"tool": spec.name})
        result = ToolResult(ok=False, error_code="TOOL_FAILED", error_message="The action failed unexpectedly.")
    latency = int((time.perf_counter() - started) * 1000)
    status = "EXECUTED" if result.ok else "FAILED"
    confirmations.mark(row.id, status)
    _audit(
        principal,
        row,
        "CONFIRMED_OK" if result.ok else "CONFIRMED_FAILED",
        status_code=result.status_code,
        latency_ms=latency,
    )

    if result.ok:
        summary, card, link = result.summary or "Done.", result.card, result.link
        content = summary + (
            " You can complete the payment with the button below." if link and link["to"].endswith("/pay") else ""
        )
    else:
        summary = f"That didn't go through: {result.error_message} ({result.error_code})."
        card = {"type": "action_result", "title": "Action failed", "summary": summary, "link": None}
        link, content = None, summary
    cards = [card] if card else []
    conv = db.session.get(Conversation, row.conversation_id)
    msg = store.add_message(conv, "assistant", content, cards, None)
    return {
        "status": status,
        "summary": summary,
        "cards": cards,
        "link": link,
        "message": {"id": str(msg.id), "content": msg.content, "cards": cards, "disclaimer": None},
    }


def reject(principal: Principal, action_id: uuid.UUID) -> dict[str, str]:
    row = confirmations.get_owned(action_id, principal.sub)
    try:
        confirmations.claim(row, "REJECTED")
    except confirmations.ActionExpired:
        _audit(principal, row, "EXPIRED")
        raise
    except Conflict:
        _audit(principal, row, "REPLAY")
        raise
    _audit(principal, row, "REJECTED")
    return {"status": "REJECTED"}
