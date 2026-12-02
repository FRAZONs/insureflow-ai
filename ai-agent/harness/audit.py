"""Append-only tool audit trail (FR-AI-08)."""

from __future__ import annotations

import re
import uuid
from typing import Any

from flask import g, has_request_context

from app.extensions import db
from app.models import ToolAudit
from insureflow_common.log import redact

_MAX_STR = 300


_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def _redact_text(text: str) -> str:
    """Redact PII patterns but keep UUIDs intact (the shared redactor's card-number pattern mangles them)."""
    out, last = [], 0
    for m in _UUID.finditer(text):
        out.append(redact(text[last : m.start()]))
        out.append(m.group(0))
        last = m.end()
    out.append(redact(text[last:]))
    return "".join(out)[:_MAX_STR]


def sanitize_args(args: Any, hide: tuple[str, ...] = ()) -> Any:
    """Redact sensitive keys/patterns and truncate long strings so the audit row stays small and safe."""
    if isinstance(args, dict):
        out = {}
        for k, v in args.items():
            if k in hide:
                out[k] = "[HIDDEN]"
            elif redact({k: ""}).get(k) == "[REDACTED]":
                out[k] = "[REDACTED]"
            else:
                out[k] = sanitize_args(v, hide)
        return out
    if isinstance(args, list):
        return [sanitize_args(v, hide) for v in args][:50]
    if isinstance(args, str):
        return _redact_text(args)
    return args


def record(
    *,
    user_id: str,
    role: str,
    tool: str,
    args: Any,
    outcome: str,
    conversation_id: uuid.UUID | None = None,
    status_code: int | None = None,
    latency_ms: int | None = None,
    confirmation_id: uuid.UUID | None = None,
    hide: tuple[str, ...] = (),
) -> None:
    safe = sanitize_args(args if isinstance(args, dict) else {"_raw": str(args)[:_MAX_STR]}, hide)
    db.session.add(
        ToolAudit(
            user_id=user_id,
            role=role,
            conversation_id=conversation_id,
            tool=str(tool)[:64],
            args=safe,
            outcome=outcome,
            status_code=status_code,
            latency_ms=latency_ms,
            confirmation_id=confirmation_id,
            request_id=getattr(g, "request_id", None) if has_request_context() else None,
        )
    )
    db.session.commit()
