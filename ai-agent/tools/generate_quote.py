"""generate_quote(product_code, sum_insured, term_years, risk_inputs) -> POST /api/quotes (READ, audited)."""

from __future__ import annotations

from typing import Any

from harness.types import READ, ArgError, ToolContext, ToolResult, ToolSpec

from .common import RISK_INPUTS_SCHEMA, SUM_INSURED_SCHEMA, fail, paise_money, sum_insured_money


def build_card(q: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "quote",
        "quote": {
            "id": q.get("id"),
            "product_code": q.get("product_code"),
            "sum_insured": paise_money(q.get("sum_insured")),
            "term_years": q.get("term_years"),
            "premium": paise_money(q.get("premium")),
            "decision": q.get("decision"),
            "decision_reasons": q.get("decision_reasons") or [],
            "breakdown": [
                {"label": b.get("label"), "value": b.get("value"), "effect": b.get("effect")}
                for b in (q.get("breakdown") or [])
                if isinstance(b, dict)
            ],
            "valid_until": q.get("valid_until"),
        },
    }


def prepare(args: dict[str, Any]) -> dict[str, Any]:
    return {
        "product_code": args["product_code"],
        "sum_insured": sum_insured_money(args["sum_insured"]),
        "term_years": args["term_years"],
        "risk_inputs": args.get("risk_inputs") or {},
    }


def run(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    res = ctx.executor.request("POST", "/api/quotes", ctx.token, json=args, request_id=ctx.request_id)
    if not res.ok:
        out = fail(res)
        if res.error_code == "RISK_INPUT_REQUIRED":
            out.error_message = (
                "More information is needed to price this: ask the user for their date of birth (or age) "
                "and whether they smoke, then call the tool again with risk_inputs."
            )
        return out
    card = build_card(res.data)
    return ToolResult(
        ok=True, data=card["quote"], card=card, summary=f"Quote {card['quote']['decision']}", status_code=res.status
    )


SPEC = ToolSpec(
    name="generate_quote",
    description=(
        "Generate a non-binding quote for one product. sum_insured is in RUPEES. "
        "If the service reports missing risk inputs, ask the user for them."
    ),
    schema={
        "type": "object",
        "properties": {
            "product_code": {"type": "string", "pattern": r"^[A-Z0-9_]{2,64}$"},
            "sum_insured": SUM_INSURED_SCHEMA,
            "term_years": {"type": "integer", "minimum": 1, "maximum": 40},
            "risk_inputs": RISK_INPUTS_SCHEMA,
        },
        "required": ["product_code", "sum_insured", "term_years"],
        "additionalProperties": False,
    },
    tier=READ,
    roles=("CLIENT", "AGENT"),
    label="Calculating your quote…",
    run=run,
    prepare=prepare,
)

__all__ = ["SPEC", "ArgError"]
