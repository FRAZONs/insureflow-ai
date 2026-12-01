"""Admin dashboard endpoints for the customers area (FR-ADM-01/02, CONTRACTS.md §5)."""

from __future__ import annotations

from flask_smorest import Blueprint

from insureflow_common.auth import require_roles

from ..schemas import AuditPageSchema, AuditQuerySchema, StatsSchema
from ..services import customers_service

blp = Blueprint("customers_admin", __name__, url_prefix="/api/admin/customers", description="Customer admin")


@blp.route("/stats", methods=["GET"])
@require_roles("ADMIN")
@blp.response(200, StatsSchema)
def stats():
    return customers_service.stats()


@blp.route("/audit", methods=["GET"])
@require_roles("ADMIN")
@blp.arguments(AuditQuerySchema, location="query")
@blp.response(200, AuditPageSchema)
def audit(query):
    return customers_service.audit_page(query["page"], query["per_page"], query.get("action"), query.get("resource_id"))
