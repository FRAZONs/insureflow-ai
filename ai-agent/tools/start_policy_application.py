"""start_policy_application(quote_id) (CONFIRM): accept the quote, then POST /api/policies.

The policy service only accepts an ACCEPTED quote, and "yes, apply" is the user's acceptance, so both calls run
inside the one confirmed action. Payment stays out of the agent.
"""

from __future__ import annotations

from typing import Any

from harness.types import CONFIRM, ToolContext, ToolResult, ToolSpec

from .common import UUID_PATTERN, fail, inr, paise_money


def prepare(args: dict[str, Any]) -> dict[str, Any]:
    return {"quote_id": args["quote_id"].lower()}


def confirm_summary(args: dict[str, Any]) -> str:
    return f"Start a policy application from quote {args['quote_id']}. No payment is taken at this step."


def run(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    accepted = ctx.executor.request(
        "POST",
        "/api/quotes/{id}/accept",
        ctx.token,
        path_params={"id": args["quote_id"]},
        json={},
        request_id=ctx.request_id,
    )
    # 409 means the quote is not OPEN (for example already ACCEPTED); the policy call below reports the real state.
    if not accepted.ok and accepted.status != 409:
        return fail(accepted)
    res = ctx.executor.request("POST", "/api/policies", ctx.token, json=args, request_id=ctx.request_id)
    if not res.ok:
        return fail(res)
    policy = res.data or {}
    status = policy.get("status")
    premium = paise_money(policy.get("premium"))
    ref = policy.get("policy_number") or policy.get("id")
    link = None
    if status == "PENDING_PAYMENT" and policy.get("id"):
        due = f" The premium due is {inr(premium['amount'])}." if premium else ""
        summary = f"Policy application {ref} was created and is awaiting payment.{due}"
        link = {"label": "Pay now", "to": f"/policies/{policy['id']}/pay"}
    elif status == "PENDING_REVIEW":
        summary = f"Policy application {ref} was created and is waiting for an underwriter's review."
    else:
        summary = f"Policy application {ref} was created (status {status})."
    card = {"type": "action_result", "title": "Policy application started", "summary": summary, "link": link}
    return ToolResult(
        ok=True,
        data={"policy_id": policy.get("id"), "policy_number": policy.get("policy_number"), "status": status},
        card=card,
        link=link,
        summary=summary,
        status_code=res.status,
    )


SPEC = ToolSpec(
    name="start_policy_application",
    description=(
        "Propose starting a policy application from an existing quote. The user must confirm before anything "
        "happens. Payment is not part of this tool."
    ),
    schema={
        "type": "object",
        "properties": {"quote_id": {"type": "string", "pattern": UUID_PATTERN}},
        "required": ["quote_id"],
        "additionalProperties": False,
    },
    tier=CONFIRM,
    roles=("CLIENT", "AGENT"),
    label="Preparing your application…",
    run=run,
    prepare=prepare,
    confirm_summary=confirm_summary,
)
