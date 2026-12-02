"""Test doubles and canned gateway payloads (no network)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from providers.base import Provider, ProviderResponse, ToolCall

GW = "http://gateway.test"


def money(rupees: float) -> dict[str, Any]:
    return {"amount": round(rupees * 100), "currency": "INR"}


def product(code: str, name: str, line: str = "HEALTH", lo: float = 500_000, hi: float = 50_000_000) -> dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "code": code,
        "name": name,
        "line": line,
        "description": f"{name} plan",
        "min_sum_insured": money(lo),
        "max_sum_insured": money(hi),
        "term_options_years": [1, 2, 3],
        "min_entry_age": 18,
        "max_entry_age": 65,
        "features": [],
        "exclusions": [],
        "is_active": True,
    }


def page(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {"items": items, "page": 1, "per_page": 50, "total": len(items), "pages": 1}


SILVER = product("HEALTH_SILVER", "Health Silver")
GOLD = product("HEALTH_GOLD", "Health Gold")
PRODUCTS = page([SILVER, GOLD])
QUOTE_ID = "11111111-1111-4111-8111-111111111111"
POLICY_ID = "22222222-2222-4222-8222-222222222222"


def quote(sum_insured: float = 1_000_000, premium: float = 12_345.67, decision: str = "APPROVED") -> dict[str, Any]:
    return {
        "id": QUOTE_ID,
        "product_code": "HEALTH_SILVER",
        "product_line": "HEALTH",
        "sum_insured": money(sum_insured),
        "term_years": 1,
        "premium": money(premium),
        "breakdown": [
            {"factor": "base", "label": "Base premium", "value": "₹10,000", "effect": "+"},
            {"factor": "age", "label": "Age band", "value": "1.2x", "effect": "x1.2"},
        ],
        "decision": decision,
        "decision_reasons": [],
        "status": "OPEN",
        "valid_until": "2026-12-31T10:00:00Z",
        "disclaimer": "Demo pricing",
    }


def policy(status: str = "PENDING_PAYMENT") -> dict[str, Any]:
    return {
        "id": POLICY_ID,
        "policy_number": None,
        "product_code": "HEALTH_SILVER",
        "status": status,
        "premium": money(12_345.67),
        "sum_insured": money(1_000_000),
        "end_date": None,
    }


def error_body(code: str, message: str) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": [], "request_id": "r1"}}


class ScriptedProvider(Provider):
    """Replays a fixed script of responses; records what the harness sent it."""

    name = "scripted"
    model = "scripted-1"

    def __init__(self, script: list[Any]):
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []

    def complete(self, system, messages, tools):
        self.calls.append({"system": system, "messages": json.loads(json.dumps(messages)), "tools": tools})
        step = self.script.pop(0)
        return step(messages) if callable(step) else step


def call(name: str, args: dict[str, Any], call_id: str | None = None) -> ProviderResponse:
    return ProviderResponse(tool_calls=[ToolCall(id=call_id or f"c_{uuid.uuid4().hex[:8]}", name=name, args=args)])


def say(text: str) -> ProviderResponse:
    return ProviderResponse(text=text)


def parse_sse(raw: str) -> list[tuple[str, dict[str, Any]]]:
    events = []
    for block in raw.strip().split("\n\n"):
        lines = block.split("\n")
        assert lines[0].startswith("event: ") and lines[1].startswith("data: ") and len(lines) == 2, block
        events.append((lines[0][7:], json.loads(lines[1][6:])))
    return events
