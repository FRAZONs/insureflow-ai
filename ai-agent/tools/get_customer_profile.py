"""get_customer_profile() -> GET /api/customers/{sub} (READ, CLIENT only)."""

from __future__ import annotations

from typing import Any

from harness.types import READ, ToolContext, ToolResult, ToolSpec

from .common import fail, pick


def run(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    res = ctx.executor.request(
        "GET", "/api/customers/{id}", ctx.token, path_params={"id": ctx.sub}, request_id=ctx.request_id
    )
    if res.status == 404:
        return ToolResult(
            ok=False,
            status_code=404,
            error_code="PROFILE_NOT_FOUND",
            error_message="The user has no customer profile yet.",
            summary="No profile yet",
        )
    if not res.ok:
        return fail(res)
    profile = pick(res.data, ("full_name", "kyc_status", "email"))
    card = {"type": "profile", "profile": profile}
    data = {**profile, **pick(res.data, ("age", "smoker", "gender"))}
    return ToolResult(ok=True, data=data, card=card, summary=f"KYC {profile.get('kyc_status')}", status_code=res.status)


SPEC = ToolSpec(
    name="get_customer_profile",
    description="Get the signed-in customer's own profile summary (name, KYC status).",
    schema={"type": "object", "properties": {}, "additionalProperties": False},
    tier=READ,
    roles=("CLIENT",),
    label="Fetching your profile…",
    run=run,
)
