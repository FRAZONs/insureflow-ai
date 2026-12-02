"""compare_policies(product_codes[], sum_insured, term_years, risk_inputs) -> POST /api/quotes/compare (READ)."""

from __future__ import annotations

from typing import Any

from harness.types import READ, ToolContext, ToolResult, ToolSpec

from .common import RISK_INPUTS_SCHEMA, SUM_INSURED_SCHEMA, fail, paise_money, sum_insured_money


def build_card(options: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "type": "comparison",
        "options": [
            {
                "product_code": o.get("product_code"),
                "name": o.get("product_name"),
                "premium": paise_money(o.get("premium")),
                "decision": o.get("decision"),
                "sum_insured": paise_money(o.get("sum_insured")),
            }
            for o in options
        ],
    }


def prepare(args: dict[str, Any]) -> dict[str, Any]:
    return {
        "product_codes": list(args["product_codes"]),
        "sum_insured": sum_insured_money(args["sum_insured"]),
        "term_years": args["term_years"],
        "risk_inputs": args.get("risk_inputs") or {},
    }


def run(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    res = ctx.executor.request("POST", "/api/quotes/compare", ctx.token, json=args, request_id=ctx.request_id)
    if not res.ok:
        out = fail(res)
        if res.error_code == "RISK_INPUT_REQUIRED":
            out.error_message = (
                "More information is needed: ask the user for their date of birth (or age) and whether they smoke."
            )
        return out
    options = [o for o in (res.data or {}).get("options", []) if isinstance(o, dict)]
    card = build_card(options)
    data = {
        "options": [
            {**c, "decision_reasons": o.get("decision_reasons") or []}
            for c, o in zip(card["options"], options, strict=True)
        ]
    }
    return ToolResult(ok=True, data=data, card=card, summary=f"Compared {len(options)} plans", status_code=res.status)


SPEC = ToolSpec(
    name="compare_policies",
    description="Compare 2-4 products side by side for the same cover and term. sum_insured is in RUPEES.",
    schema={
        "type": "object",
        "properties": {
            "product_codes": {
                "type": "array",
                "items": {"type": "string", "pattern": r"^[A-Z0-9_]{2,64}$"},
                "minItems": 2,
                "maxItems": 4,
            },
            "sum_insured": SUM_INSURED_SCHEMA,
            "term_years": {"type": "integer", "minimum": 1, "maximum": 40},
            "risk_inputs": RISK_INPUTS_SCHEMA,
        },
        "required": ["product_codes", "sum_insured", "term_years"],
        "additionalProperties": False,
    },
    tier=READ,
    roles=("CLIENT", "AGENT", "ADMIN"),
    label="Comparing plans…",
    run=run,
    prepare=prepare,
)
