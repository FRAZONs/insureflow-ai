"""get_payment_history(limit?) -> GET /api/payments/customer/{sub} (READ, CLIENT only)."""

from __future__ import annotations

from typing import Any

from harness.types import READ, ToolContext, ToolResult, ToolSpec

from .common import fail, items_of, paise_money


def build_card(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "type": "payments",
        "items": [
            {
                "id": p.get("id"),
                "amount": paise_money(p.get("amount")),
                "status": p.get("status"),
                "paid_at": p.get("paid_at"),
            }
            for p in items
        ],
    }


def run(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    res = ctx.executor.request(
        "GET",
        "/api/payments/customer/{id}",
        ctx.token,
        path_params={"id": ctx.sub},
        params={"per_page": args.get("limit", 10)},
        request_id=ctx.request_id,
    )
    if not res.ok:
        return fail(res)
    items = items_of(res.data)
    card = build_card(items)
    return ToolResult(
        ok=True, data={"payments": card["items"]}, card=card, summary=f"{len(items)} payment(s)", status_code=res.status
    )


SPEC = ToolSpec(
    name="get_payment_history",
    description="List the signed-in customer's recent payments.",
    schema={
        "type": "object",
        "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 50}},
        "additionalProperties": False,
    },
    tier=READ,
    roles=("CLIENT",),
    label="Fetching your payments…",
    run=run,
)
