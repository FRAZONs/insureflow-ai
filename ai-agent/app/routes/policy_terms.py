"""Claim timing for a product and policy start date (FR-AI-15): read from approved policy wording metadata."""

from __future__ import annotations

from flask_smorest import Blueprint

from app.schemas import ClaimTimingSchema, PolicyTermsQuerySchema
from insureflow_common.auth import require_roles
from insureflow_common.errors import NotFound
from rag.terms import claim_timing

blp = Blueprint("policy_terms", __name__, url_prefix="/api/agent/policy-terms", description="Policy terms")


@blp.route("", methods=["GET"])
@require_roles("CLIENT", "AGENT", "ADMIN")
@blp.arguments(PolicyTermsQuerySchema, location="query")
@blp.response(200, ClaimTimingSchema)
def get_policy_terms(query):
    """When accident and illness claims can be made, from the wording in force at the policy start.

    Product terms only: no customer data is read or returned. 404 when the wording states no waiting period.
    """
    timing = claim_timing(query["product_code"], query["start_date"])
    if timing is None:
        raise NotFound("No waiting period is recorded for this product.", code="TERMS_NOT_FOUND")
    return timing
