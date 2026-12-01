"""Admin dashboard endpoints for the billing area (FR-BIL-10, FR-ADM-01/02/03)."""

from __future__ import annotations

from flask_smorest import Blueprint

from insureflow_common.auth import require_roles

from ..schemas import AuditPageSchema, AuditQuerySchema, BillingConfigSchema, StatsSchema
from ..services import admin_service, settings_service

blp = Blueprint("billing_admin", __name__, url_prefix="/api/admin/billing", description="Billing admin")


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


@blp.route("/config", methods=["GET"])
@require_roles("ADMIN")
@blp.response(200, BillingConfigSchema)
def get_config():
    return settings_service.get_config()


@blp.route("/config", methods=["PUT"])
@require_roles("ADMIN")
@blp.arguments(BillingConfigSchema)
@blp.response(200, BillingConfigSchema)
def put_config(data):
    return settings_service.update_config(data)
