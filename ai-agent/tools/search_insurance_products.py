"""search_insurance_products(line?, query?) -> GET /api/products (READ)."""

from __future__ import annotations

from typing import Any

from harness.types import READ, ToolContext, ToolResult, ToolSpec

from .common import fail, items_of, paise_money

CARD_KEYS = ("code", "name", "line", "description")


def build_card(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "type": "products",
        "items": [
            {
                **{k: p.get(k) for k in CARD_KEYS},
                "min_sum_insured": paise_money(p.get("min_sum_insured")),
                "max_sum_insured": paise_money(p.get("max_sum_insured")),
                "term_options_years": p.get("term_options_years") or [],
            }
            for p in items
        ],
    }


def run(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    params: dict[str, Any] = {"active": "true", "per_page": 50}
    if args.get("line"):
        params["line"] = args["line"]
    res = ctx.executor.request("GET", "/api/products", ctx.token, params=params, request_id=ctx.request_id)
    if not res.ok:
        return fail(res)
    items = items_of(res.data)
    query = (args.get("query") or "").lower().split()
    if query:
        items = [
            p
            for p in items
            if all(w in f"{p.get('name', '')} {p.get('description', '')} {p.get('code', '')}".lower() for w in query)
        ]
    card = build_card(items)
    data = {
        "products": [
            {**c, "min_entry_age": p.get("min_entry_age"), "max_entry_age": p.get("max_entry_age")}
            for c, p in zip(card["items"], items, strict=True)
        ]
    }
    return ToolResult(ok=True, data=data, card=card, summary=f"{len(items)} product(s) found", status_code=res.status)


SPEC = ToolSpec(
    name="search_insurance_products",
    description="Search the active insurance products. Optionally filter by line (LIFE, HEALTH, MOTOR, TRAVEL) or text.",
    schema={
        "type": "object",
        "properties": {
            "line": {"enum": ["LIFE", "HEALTH", "MOTOR", "TRAVEL"]},
            "query": {"type": "string", "maxLength": 100},
        },
        "additionalProperties": False,
    },
    tier=READ,
    roles=("CLIENT", "AGENT", "ADMIN"),
    label="Searching products…",
    run=run,
)
