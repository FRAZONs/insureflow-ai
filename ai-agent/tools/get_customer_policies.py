"""get_customer_policies(status?) -> GET /api/policies (READ)."""

from __future__ import annotations

from typing import Any

from harness.types import READ, ToolContext, ToolResult, ToolSpec

from .common import fail, items_of, paise_money

STATUSES = ["PENDING_REVIEW", "PENDING_PAYMENT", "ACTIVE", "EXPIRED", "CANCELLED", "REJECTED"]


def build_card(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "type": "policies",
        "items": [
            {
                "id": p.get("id"),
                "policy_number": p.get("policy_number"),
                "product_code": p.get("product_code"),
                "status": p.get("status"),
                "premium": paise_money(p.get("premium")),
                "sum_insured": paise_money(p.get("sum_insured")),
                "end_date": p.get("end_date"),
            }
            for p in items
        ],
    }


def run(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    params: dict[str, Any] = {"per_page": 20}
    if args.get("status"):
        params["status"] = args["status"]
    res = ctx.executor.request("GET", "/api/policies", ctx.token, params=params, request_id=ctx.request_id)
    if not res.ok:
        return fail(res)
    items = items_of(res.data)
    card = build_card(items)
    return ToolResult(
        ok=True,
        data={"policies": card["items"]},
        card=card,
        summary=f"{len(items)} polic{'y' if len(items) == 1 else 'ies'}",
        status_code=res.status,
    )


SPEC = ToolSpec(
    name="get_customer_policies",
    description="List the user's policies (what the signed-in user is allowed to see), optionally by status.",
    schema={
        "type": "object",
        "properties": {"status": {"enum": STATUSES}},
        "additionalProperties": False,
    },
    tier=READ,
    roles=("CLIENT", "AGENT", "ADMIN"),
    label="Looking up policies…",
    run=run,
)
