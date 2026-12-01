"""Admin dashboard endpoints for the identity area (FR-ADM-01/02)."""

from __future__ import annotations

from flask_smorest import Blueprint

from insureflow_common.auth import require_roles

from ..schemas import AuditPageSchema, AuditQuerySchema, StatsSchema
from ..services import users_service

blp = Blueprint("identity_admin", __name__, url_prefix="/api/admin/identity", description="Identity admin")


@blp.route("/stats", methods=["GET"])
@require_roles("ADMIN")
@blp.response(200, StatsSchema)
def stats():
    return users_service.stats()


@blp.route("/audit", methods=["GET"])
@require_roles("ADMIN")
@blp.arguments(AuditQuerySchema, location="query")
@blp.response(200, AuditPageSchema)
def audit(query):
    return users_service.audit_page(query["page"], query["per_page"], query.get("action"), query.get("resource_id"))
