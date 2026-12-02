"""submit_claim(policy_id, incident_date, amount, description, claim_type?) -> POST /api/claims (CONFIRM)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from harness.types import CONFIRM, ArgError, ToolContext, ToolResult, ToolSpec

from .common import DATE_PATTERN, UUID_PATTERN, fail, inr, paise_money, sum_insured_money

CLAIM_TYPES = [
    "HOSPITALIZATION",
    "OUTPATIENT",
    "ACCIDENT",
    "DEATH",
    "DISABILITY",
    "CRITICAL_ILLNESS",
    "VEHICLE_DAMAGE",
    "THEFT",
    "THIRD_PARTY",
    "TRIP_CANCELLATION",
    "BAGGAGE_LOSS",
    "OTHER",
]


def prepare(args: dict[str, Any]) -> dict[str, Any]:
    try:
        incident = date.fromisoformat(args["incident_date"])
    except ValueError as exc:
        raise ArgError("incident_date is not a valid date") from exc
    if incident > datetime.now(UTC).date():
        raise ArgError("incident_date cannot be in the future")
    return {
        "policy_id": args["policy_id"].lower(),
        "claim_type": args.get("claim_type") or "OTHER",
        "incident_date": incident.isoformat(),
        "description": args["description"].strip(),
        "claimed_amount": sum_insured_money(args["amount"]),
    }


def confirm_summary(args: dict[str, Any]) -> str:
    desc = args["description"]
    desc = desc if len(desc) <= 120 else desc[:117] + "..."
    return (
        f"Submit a {args['claim_type']} claim for {inr(args['claimed_amount']['amount'])} against policy "
        f'{args["policy_id"]} for an incident on {args["incident_date"]}. Description: "{desc}"'
    )


def run(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    res = ctx.executor.request("POST", "/api/claims", ctx.token, json=args, request_id=ctx.request_id)
    if not res.ok:
        return fail(res)
    claim = res.data or {}
    amount = paise_money(claim.get("claimed_amount")) or args["claimed_amount"]
    number = claim.get("claim_number") or "your claim"
    summary = f"Claim {number} was submitted for {inr(amount['amount'])} (status {claim.get('status', 'SUBMITTED')})."
    link = {"label": "View claim", "to": f"/claims/{claim['id']}"} if claim.get("id") else None
    card = {"type": "action_result", "title": "Claim submitted", "summary": summary, "link": link}
    return ToolResult(
        ok=True,
        data={"claim_id": claim.get("id"), "claim_number": claim.get("claim_number"), "status": claim.get("status")},
        card=card,
        link=link,
        summary=summary,
        status_code=res.status,
    )


SPEC = ToolSpec(
    name="submit_claim",
    description=(
        "Propose filing a claim on one of the user's policies. The user must confirm before anything happens. "
        "amount is the claimed amount in RUPEES; incident_date is YYYY-MM-DD."
    ),
    schema={
        "type": "object",
        "properties": {
            "policy_id": {"type": "string", "pattern": UUID_PATTERN},
            "incident_date": {"type": "string", "pattern": DATE_PATTERN},
            "amount": {"type": "number", "exclusiveMinimum": 0},
            "description": {"type": "string", "minLength": 10, "maxLength": 2000},
            "claim_type": {"enum": CLAIM_TYPES},
        },
        "required": ["policy_id", "incident_date", "amount", "description"],
        "additionalProperties": False,
    },
    tier=CONFIRM,
    roles=("CLIENT", "AGENT"),
    label="Preparing your claim…",
    run=run,
    prepare=prepare,
    confirm_summary=confirm_summary,
    audit_redact=("description",),
)
