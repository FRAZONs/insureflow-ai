"""ADMIN-only agent audit trail and statistics (FR-AI-08)."""

from __future__ import annotations

from flask_smorest import Blueprint
from sqlalchemy import select

from app import store
from app.extensions import db
from app.models import ToolAudit
from app.schemas import AuditPageSchema, AuditQuerySchema, StatsSchema
from harness.sse import iso_z
from insureflow_common.auth import require_roles
from insureflow_common.pagination import paginate

audit_blp = Blueprint("agent_audit", __name__, url_prefix="/api/agent", description="Agent audit trail")
stats_blp = Blueprint("agent_stats", __name__, url_prefix="/api/admin/agent", description="Agent statistics")


def _row(a: ToolAudit) -> dict:
    return {
        "id": str(a.id),
        "user_id": a.user_id,
        "role": a.role,
        "conversation_id": str(a.conversation_id) if a.conversation_id else None,
        "tool": a.tool,
        "args": a.args,
        "outcome": a.outcome,
        "status_code": a.status_code,
        "latency_ms": a.latency_ms,
        "confirmation_id": str(a.confirmation_id) if a.confirmation_id else None,
        "request_id": a.request_id,
        "created_at": iso_z(a.created_at),
    }


@audit_blp.route("/audit", methods=["GET"])
@require_roles("ADMIN")
@audit_blp.arguments(AuditQuerySchema, location="query")
@audit_blp.response(200, AuditPageSchema)
def audit(query):
    stmt = select(ToolAudit).order_by(ToolAudit.created_at.desc())
    if query.get("tool"):
        stmt = stmt.where(ToolAudit.tool == query["tool"])
    if query.get("user_id"):
        stmt = stmt.where(ToolAudit.user_id == query["user_id"])
    page = paginate(db.session, stmt, query["page"], query["per_page"])
    page["items"] = [_row(a) for a in page["items"]]
    return page


@stats_blp.route("/stats", methods=["GET"])
@require_roles("ADMIN")
@stats_blp.response(200, StatsSchema)
def stats():
    return store.stats()
