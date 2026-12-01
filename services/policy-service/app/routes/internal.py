"""Service-to-service endpoints (ADR-09, docs/CONTRACTS.md §3). Blocked at the gateway."""

from __future__ import annotations

from flask_smorest import Blueprint

from insureflow_common.auth import require_service

from ..schemas import InternalPolicySchema, ProductSchema
from ..services import policies_service, products_service

blp = Blueprint("policy_internal", __name__, url_prefix="/internal", description="Internal (service-only)")


@blp.route("/products/<string:code>", methods=["GET"])
@require_service
@blp.response(200, ProductSchema)
def get_product_by_code(code):
    return products_service.get_product_by_code(code)


@blp.route("/policies/<uuid:policy_id>", methods=["GET"])
@require_service
@blp.response(200, InternalPolicySchema)
def get_policy(policy_id):
    return policies_service.get_policy_internal(policy_id)
