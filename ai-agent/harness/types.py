"""Shared harness types: tool specs, results and execution context."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

READ = "READ"
CONFIRM = "CONFIRM"
MAX_RUPEES = 10**11  # INR 10,000 crore; the quote and claims services cap at 10**13 paise


class ArgError(ValueError):
    """Raised by a tool's ``prepare`` when arguments are well-formed but unacceptable."""


def rupees_to_paise(value: Any) -> int:
    """Convert a rupee amount (as given by the model) to integer paise, validating bounds."""
    if isinstance(value, bool) or not isinstance(value, int | float | str | Decimal):
        raise ArgError("amount must be a number of rupees")
    try:
        paise = int((Decimal(str(value)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError) as exc:
        raise ArgError("amount must be a number of rupees") from exc
    if paise < 100:
        raise ArgError("amount must be at least 1 rupee")
    if paise > MAX_RUPEES * 100:
        raise ArgError("amount is above the supported maximum")
    return paise


def money(paise: int) -> dict[str, Any]:
    return {"amount": int(paise), "currency": "INR"}


@dataclass
class ExecResult:
    """Outcome of one gateway call. Never raises; failures are structured."""

    status: int | None
    data: Any = None
    error_code: str | None = None
    error_message: str | None = None
    details: list[Any] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status is not None and 200 <= self.status < 300


@dataclass
class ToolResult:
    ok: bool
    data: Any = None  # model-facing payload (compact, no other users' data)
    summary: str | None = None  # short text for the tool_status event
    card: dict[str, Any] | None = None
    link: dict[str, str] | None = None
    status_code: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    details: list[Any] = field(default_factory=list)

    def model_payload(self) -> dict[str, Any]:
        if self.ok:
            return {"ok": True, "data": self.data}
        err: dict[str, Any] = {"code": self.error_code or "TOOL_ERROR", "message": self.error_message or "failed"}
        if self.details:
            err["details"] = self.details
        return {"ok": False, "error": err}


@dataclass
class ToolContext:
    sub: str
    role: str
    token: str
    executor: Any
    request_id: str | None = None
    retriever: Any = None  # rag.retriever.Retriever; only search_knowledge_base uses it


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: dict[str, Any]
    tier: str
    roles: tuple[str, ...]
    label: str
    run: Callable[[ToolContext, dict[str, Any]], ToolResult]
    prepare: Callable[[dict[str, Any]], dict[str, Any]] = lambda a: a
    confirm_summary: Callable[[dict[str, Any]], str] | None = None
    audit_redact: tuple[str, ...] = ()
