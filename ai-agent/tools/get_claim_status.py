"""get_claim_status(claim_id | claim_number) -> GET /api/claims/{id} (READ)."""

from __future__ import annotations

from typing import Any

from harness.types import READ, ToolContext, ToolResult, ToolSpec

from .common import UUID_PATTERN, fail, items_of, paise_money


def build_card(c: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "claim",
        "claim": {
            "id": c.get("id"),
            "claim_number": c.get("claim_number"),
            "status": c.get("status"),
            "claimed_amount": paise_money(c.get("claimed_amount")),
            "approved_amount": paise_money(c.get("approved_amount")),
            "history": [
                {"to_status": h.get("to_status"), "comment": h.get("comment"), "at": h.get("at")}
                for h in (c.get("history") or [])
                if isinstance(h, dict)
            ],
        },
    }


def _not_found() -> ToolResult:
    return ToolResult(
        ok=False,
        status_code=404,
        error_code="CLAIM_NOT_FOUND",
        error_message="No claim with that identifier was found for this user.",
        summary="Claim not found",
    )


def run(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    claim_id = args.get("claim_id")
    if not claim_id:
        if ctx.role != "CLIENT":
            return ToolResult(
                ok=False,
                error_code="CLAIM_ID_REQUIRED",
                error_message="Lookup by claim number is only available to customers; provide the claim id.",
                summary="Claim id required",
            )
        wanted = str(args["claim_number"]).strip().upper()
        listing = ctx.executor.request(
            "GET",
            "/api/claims/customer/{id}",
            ctx.token,
            path_params={"id": ctx.sub},
            params={"per_page": 100},
            request_id=ctx.request_id,
        )
        if not listing.ok:
            return fail(listing)
        match = next((c for c in items_of(listing.data) if str(c.get("claim_number", "")).upper() == wanted), None)
        if match is None:
            return _not_found()
        claim_id = str(match["id"])
    res = ctx.executor.request(
        "GET", "/api/claims/{id}", ctx.token, path_params={"id": claim_id}, request_id=ctx.request_id
    )
    if res.status == 404:
        return _not_found()
    if not res.ok:
        return fail(res)
    card = build_card(res.data)
    claim = card["claim"]
    # Free-text history comments are untrusted; they stay in the card but are not given to the model.
    data = {k: v for k, v in claim.items() if k != "history"}
    data["history"] = [{"to_status": h["to_status"], "at": h["at"]} for h in claim["history"]]
    return ToolResult(ok=True, data=data, card=card, summary=f"Claim {claim['status']}", status_code=res.status)


SPEC = ToolSpec(
    name="get_claim_status",
    description=(
        "Get the status of one claim. Pass exactly one of claim_id (UUID) or claim_number (e.g. CLM-2026-000123)."
    ),
    # "Exactly one identifier" is expressed as min/maxProperties = 1 (with additionalProperties false and two
    # properties this equals oneOf-required). OpenAI-compatible APIs, including Azure AI Foundry, reject a
    # top-level oneOf/anyOf/allOf in function parameters (ADR-20).
    schema={
        "type": "object",
        "properties": {
            "claim_id": {"type": "string", "pattern": UUID_PATTERN},
            "claim_number": {"type": "string", "pattern": r"^[A-Za-z0-9-]{3,40}$"},
        },
        "minProperties": 1,
        "maxProperties": 1,
        "additionalProperties": False,
    },
    tier=READ,
    roles=("CLIENT", "AGENT", "ADMIN"),
    label="Checking claim status…",
    run=run,
)

__all__ = ["SPEC", "paise_money"]
