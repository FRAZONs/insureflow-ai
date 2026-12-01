"""Service-to-service endpoints (ADR-09, docs/CONTRACTS.md §3). Blocked at the gateway."""

from __future__ import annotations

from flask_smorest import Blueprint

from insureflow_common.auth import require_service

from ..schemas import ConvertRequestSchema, InternalQuoteSchema
from ..services import quotes_service

blp = Blueprint("quotes_internal", __name__, url_prefix="/internal", description="Internal (service-only)")


@blp.route("/quotes/<uuid:quote_id>", methods=["GET"])
@require_service
@blp.response(200, InternalQuoteSchema)
def get_quote(quote_id):
    return quotes_service.get_internal(quote_id)


@blp.route("/quotes/<uuid:quote_id>/convert", methods=["POST"])
@require_service
@blp.arguments(ConvertRequestSchema)
@blp.response(200, InternalQuoteSchema)
def convert_quote(data, quote_id):
    """Mark an ACCEPTED quote CONVERTED (idempotent for the same policy_id; 409 otherwise)."""
    return quotes_service.convert_quote(quote_id, data["policy_id"])
