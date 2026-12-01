"""Quote endpoints (FR-QUO-01..06, FR-QUO-08). AGENT access is deferred (403) in v1."""

from __future__ import annotations

from flask import url_for
from flask_smorest import Blueprint

from insureflow_common.auth import current_principal, require_auth, require_roles

from ..schemas import (
    CompareRequestSchema,
    CompareResponseSchema,
    QuoteListQuerySchema,
    QuotePageSchema,
    QuoteRequestSchema,
    QuoteSchema,
)
from ..services import quotes_service

blp = Blueprint("quotes", __name__, url_prefix="/api/quotes", description="Quotes")


@blp.route("", methods=["POST"])
@require_roles("CLIENT")
@blp.arguments(QuoteRequestSchema)
@blp.response(201, QuoteSchema)
def create_quote(data):
    """Price and underwrite a quote for the calling customer (valid 30 days)."""
    quote = quotes_service.create_quote(data, current_principal())
    return quote, {"Location": url_for("quotes.get_quote", quote_id=quote.id)}


@blp.route("/compare", methods=["POST"])
@require_auth
@blp.arguments(CompareRequestSchema)
@blp.response(200, CompareResponseSchema)
def compare(data):
    """Side-by-side premiums for 2-4 products. Nothing is persisted."""
    return quotes_service.compare(data, current_principal())


@blp.route("/customer/<uuid:customer_id>", methods=["GET"])
@require_roles("CLIENT", "ADMIN")
@blp.arguments(QuoteListQuerySchema, location="query")
@blp.response(200, QuotePageSchema)
def list_for_customer(query, customer_id):
    return quotes_service.list_for_customer(
        customer_id, current_principal(), query["page"], query["per_page"], query.get("status")
    )


@blp.route("/<uuid:quote_id>", methods=["GET"])
@require_roles("CLIENT", "ADMIN")
@blp.response(200, QuoteSchema)
def get_quote(quote_id):
    return quotes_service.get_quote(quote_id, current_principal())


@blp.route("/<uuid:quote_id>", methods=["DELETE"])
@require_roles("CLIENT")
@blp.response(200, QuoteSchema)
def withdraw_quote(quote_id):
    """Withdraw an OPEN quote (status becomes WITHDRAWN; the record is kept)."""
    return quotes_service.withdraw_quote(quote_id, current_principal())


@blp.route("/<uuid:quote_id>/accept", methods=["POST"])
@require_roles("CLIENT")
@blp.response(200, QuoteSchema)
def accept_quote(quote_id):
    return quotes_service.accept_quote(quote_id, current_principal())
