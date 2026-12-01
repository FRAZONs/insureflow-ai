"""Payment and refund endpoints (FR-BIL-01..07, FR-BIL-10)."""

from __future__ import annotations

from flask import jsonify, request
from flask_smorest import Blueprint

from insureflow_common.auth import current_principal, require_roles
from insureflow_common.pagination import PageQuerySchema

from ..schemas import (
    PaymentCreateSchema,
    PaymentListQuerySchema,
    PaymentPageSchema,
    PaymentSchema,
    RefundCreateSchema,
    RefundSchema,
)
from ..services import idempotency, payments_service
from ..services.idempotency import Outcome

blp = Blueprint("payments", __name__, url_prefix="/api/payments", description="Payments (simulated gateway)")


def _respond(outcome: Outcome):
    resp = jsonify(outcome.body)
    resp.status_code = outcome.status
    for key, value in outcome.headers.items():
        resp.headers[key] = value
    if outcome.replayed:
        resp.headers["Idempotent-Replayed"] = "true"
    return resp


@blp.route("", methods=["POST"])
@require_roles("CLIENT")
@blp.arguments(PaymentCreateSchema)
@blp.response(201, PaymentSchema)
@blp.alt_response(200, schema=PaymentSchema, description="Idempotent replay")
@blp.alt_response(202, schema=PaymentSchema, description="Pending at the gateway (tok_timeout)")
def create_payment(data):
    """Pay a PENDING_PAYMENT policy. Requires an `Idempotency-Key` (UUID) header.

    SIMULATED gateway: `tok_success`, `tok_declined`, `tok_insufficient_funds`, `tok_timeout`.
    """
    key = idempotency.parse_key(request.headers.get(idempotency.HEADER))
    return _respond(payments_service.create_payment(current_principal(), key, data))


@blp.route("", methods=["GET"])
@require_roles("ADMIN")
@blp.arguments(PaymentListQuerySchema, location="query")
@blp.response(200, PaymentPageSchema)
def list_payments(query):
    return payments_service.list_payments(query)


@blp.route("/<uuid:payment_id>", methods=["GET"])
@require_roles("CLIENT", "ADMIN")
@blp.response(200, PaymentSchema)
def get_payment(payment_id):
    return payments_service.payment_view(payments_service.get_payment(current_principal(), payment_id))


@blp.route("/customer/<uuid:customer_id>", methods=["GET"])
@require_roles("CLIENT", "ADMIN")
@blp.arguments(PageQuerySchema, location="query")
@blp.response(200, PaymentPageSchema)
def list_customer_payments(query, customer_id):
    return payments_service.list_customer_payments(current_principal(), customer_id, query["page"], query["per_page"])


@blp.route("/<uuid:payment_id>/refund", methods=["POST"])
@require_roles("ADMIN")
@blp.arguments(RefundCreateSchema)
@blp.response(201, RefundSchema)
@blp.alt_response(200, schema=RefundSchema, description="Idempotent replay")
def refund_payment(data, payment_id):
    """Refund up to the refundable balance. Requires an `Idempotency-Key` (UUID) header."""
    key = idempotency.parse_key(request.headers.get(idempotency.HEADER))
    return _respond(payments_service.refund_payment(current_principal(), payment_id, key, data))
