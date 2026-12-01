"""Admin dashboard endpoints for the quotes area (FR-ADM-01/02)."""

from __future__ import annotations

from flask_smorest import Blueprint

from insureflow_common.auth import require_roles

from ..schemas import AuditPageSchema, AuditQuerySchema, StatsSchema
from ..services import admin_service

blp = Blueprint("quotes_admin", __name__, url_prefix="/api/admin/quotes", description="Quotes admin")


@blp.route("/stats", methods=["GET"])
@require_roles("ADMIN")
@blp.response(200, StatsSchema)
def stats():
    return admin_service.stats()


@blp.route("/audit", methods=["GET"])
@require_roles("ADMIN")
@blp.arguments(AuditQuerySchema, location="query")
@blp.response(200, AuditPageSchema)
def audit(query):
    return admin_service.audit_page(query["page"], query["per_page"], query.get("action"), query.get("resource_id"))
