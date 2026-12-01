"""Service-to-service endpoints (ADR-09, CONTRACTS.md §3). Blocked at the gateway."""

from __future__ import annotations

from flask_smorest import Blueprint

from insureflow_common.auth import require_service

from ..schemas import CustomerSummarySchema
from ..services import customers_service

blp = Blueprint("customers_internal", __name__, url_prefix="/internal", description="Internal (service-only)")


@blp.route("/customers/<uuid:customer_id>/summary", methods=["GET"])
@require_service
@blp.response(200, CustomerSummarySchema)
def customer_summary(customer_id):
    return customers_service.summary(customer_id)
