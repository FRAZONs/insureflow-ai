"""Pricing rule set (FR-QUO-02). v1 is defined in code; publishing versions (FR-QUO-07) comes later."""

from __future__ import annotations

from flask_smorest import Blueprint

from insureflow_common.auth import require_roles

from ..domain.pricing import rule_set
from ..schemas import PricingRulesSchema

blp = Blueprint("pricing_rules", __name__, url_prefix="/api/pricing-rules", description="Pricing rules")


@blp.route("", methods=["GET"])
@require_roles("ADMIN")
@blp.response(200, PricingRulesSchema)
def get_rules():
    return rule_set()
