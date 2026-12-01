"""Admin dashboard endpoints for the claims area (FR-ADM-01/02)."""

from __future__ import annotations

from flask_smorest import Blueprint

from insureflow_common.auth import require_roles

from ..schemas import AuditPageSchema, AuditQuerySchema, StatsSchema
from ..services import claims_service

blp = Blueprint("claims_admin", __name__, url_prefix="/api/admin/claims", description="Claims admin")


@blp.route("/stats", methods=["GET"])
@require_roles("ADMIN")
@blp.response(200, StatsSchema)
def stats():
    return claims_service.stats()


@blp.route("/audit", methods=["GET"])
@require_roles("ADMIN")
@blp.arguments(AuditQuerySchema, location="query")
@blp.response(200, AuditPageSchema)
def audit(query):
    return claims_service.audit_page(query["page"], query["per_page"], query.get("action"), query.get("resource_id"))
