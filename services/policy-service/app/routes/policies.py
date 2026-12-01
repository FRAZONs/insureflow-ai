"""Policy endpoints (FR-POL-03..11). Ownership is enforced in the service layer."""

from __future__ import annotations

from flask import url_for
from flask_smorest import Blueprint

from insureflow_common.auth import current_principal, require_roles

from ..schemas import (
    PolicyCancelSchema,
    PolicyCreateSchema,
    PolicyDecisionSchema,
    PolicyPageSchema,
    PolicyQuerySchema,
    PolicySchema,
)
from ..services import policies_service

blp = Blueprint("policies", __name__, url_prefix="/api/policies", description="Policies")


@blp.route("", methods=["POST"])
@require_roles("CLIENT", "AGENT")
@blp.arguments(PolicyCreateSchema)
@blp.response(201, PolicySchema)
def create_policy(data):
    policy = policies_service.create_policy(current_principal(), data["quote_id"])
    return policy, 201, {"Location": url_for("policies.get_policy", policy_id=policy.id)}


@blp.route("", methods=["GET"])
@require_roles("CLIENT", "AGENT", "ADMIN")
@blp.arguments(PolicyQuerySchema, location="query")
@blp.response(200, PolicyPageSchema)
def list_policies(query):
    return policies_service.list_policies(current_principal(), query)


@blp.route("/<uuid:policy_id>", methods=["GET"])
@require_roles("CLIENT", "AGENT", "ADMIN")
@blp.response(200, PolicySchema)
def get_policy(policy_id):
    return policies_service.get_policy(current_principal(), policy_id)


@blp.route("/<uuid:policy_id>", methods=["PUT"])
@require_roles("ADMIN")
@blp.arguments(PolicyDecisionSchema)
@blp.response(200, PolicySchema)
def review_policy(data, policy_id):
    """Admin decision on a PENDING_REVIEW policy: APPROVE -> PENDING_PAYMENT, REJECT -> REJECTED."""
    return policies_service.review_policy(policy_id, data["decision"], data.get("reason"))


@blp.route("/<uuid:policy_id>/cancel", methods=["POST"])
@require_roles("CLIENT", "ADMIN")
@blp.arguments(PolicyCancelSchema)
@blp.response(200, PolicySchema)
def cancel_policy(data, policy_id):
    return policies_service.cancel_policy(current_principal(), policy_id, data["reason"])
