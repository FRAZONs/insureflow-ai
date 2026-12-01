"""Request/response schemas. Unknown fields are rejected (marshmallow default RAISE)."""

from __future__ import annotations

from marshmallow import Schema, fields, validate

from insureflow_common.pagination import PageQuerySchema, page_schema

from ..domain.billing import MAX_TAX_RATE_BPS, PAYMENT_STATUSES, PAYMENT_TYPES

MAX_AMOUNT_PAISE = 10**13  # 10 lakh crore rupees: far above any demo value


class MoneySchema(Schema):
    amount = fields.Integer(required=True, strict=True, validate=validate.Range(min=0, max=MAX_AMOUNT_PAISE))
    currency = fields.String(required=True, validate=validate.OneOf(["INR"]))


class PaymentCreateSchema(Schema):
    policy_id = fields.UUID(required=True)
    payment_token = fields.String(
        required=True, validate=[validate.Length(min=1, max=64), validate.Regexp(r"^tok_[A-Za-z0-9_]+$")]
    )
    brand = fields.String(validate=validate.Length(min=1, max=16))
    last4 = fields.String(validate=validate.Regexp(r"^[0-9]{4}$"))


class PaymentSchema(Schema):
    id = fields.UUID()
    type = fields.String()
    status = fields.String()
    customer_id = fields.UUID()
    policy_id = fields.UUID(allow_none=True)
    claim_id = fields.UUID(allow_none=True)
    amount = fields.Nested(MoneySchema)
    premium = fields.Nested(MoneySchema)
    tax = fields.Nested(MoneySchema)
    tax_rate_bps = fields.Integer()
    refunded_amount = fields.Nested(MoneySchema)
    card_brand = fields.String(allow_none=True)
    card_last4 = fields.String(allow_none=True)
    gateway_ref = fields.String(allow_none=True)
    failure_reason = fields.String(allow_none=True)
    invoice_id = fields.UUID(allow_none=True)
    paid_at = fields.DateTime(allow_none=True)
    created_at = fields.DateTime()
    updated_at = fields.DateTime()


PaymentPageSchema = page_schema(PaymentSchema, "PaymentPage")


class PaymentListQuerySchema(PageQuerySchema):
    status = fields.String(validate=validate.OneOf(PAYMENT_STATUSES))
    type = fields.String(validate=validate.OneOf(PAYMENT_TYPES))
    date_from = fields.Date(data_key="from")
    date_to = fields.Date(data_key="to")


class RefundCreateSchema(Schema):
    amount = fields.Nested(MoneySchema, required=True)
    reason = fields.String(required=True, validate=validate.Length(min=3, max=500))


class RefundSchema(Schema):
    id = fields.UUID()
    payment_id = fields.UUID()
    amount = fields.Nested(MoneySchema)
    reason = fields.String()
    created_by = fields.String(allow_none=True)
    created_at = fields.DateTime()
    payment = fields.Nested(PaymentSchema)


class InvoiceLineSchema(Schema):
    line_no = fields.Integer()
    description = fields.String()
    amount = fields.Nested(MoneySchema)


class InvoiceSchema(Schema):
    id = fields.UUID()
    invoice_number = fields.String()
    payment_id = fields.UUID()
    customer_id = fields.UUID()
    policy_id = fields.UUID()
    subtotal = fields.Nested(MoneySchema)
    tax = fields.Nested(MoneySchema)
    tax_rate_bps = fields.Integer()
    total = fields.Nested(MoneySchema)
    lines = fields.List(fields.Nested(InvoiceLineSchema))
    issued_at = fields.DateTime()
    simulated = fields.Boolean()


class BillingConfigSchema(Schema):
    tax_rate_bps = fields.Integer(required=True, strict=True, validate=validate.Range(min=0, max=MAX_TAX_RATE_BPS))


class AuditQuerySchema(PageQuerySchema):
    action = fields.String(validate=validate.Length(max=64))
    resource_id = fields.String(validate=validate.Length(max=64))


class AuditEntrySchema(Schema):
    id = fields.String()
    occurred_at = fields.DateTime()
    actor_id = fields.String(allow_none=True)
    actor_role = fields.String(allow_none=True)
    action = fields.String()
    resource_type = fields.String()
    resource_id = fields.String(allow_none=True)
    outcome = fields.String()
    request_id = fields.String(allow_none=True)
    details = fields.Dict()


AuditPageSchema = page_schema(AuditEntrySchema, "BillingAuditPage")


class StatsSchema(Schema):
    total_collected = fields.Nested(MoneySchema)
    total_refunded = fields.Nested(MoneySchema)
    total_payouts = fields.Nested(MoneySchema)
    net_revenue = fields.Nested(MoneySchema)
    revenue_last_30_days = fields.Nested(MoneySchema)
    payments_by_status = fields.Dict(keys=fields.String(), values=fields.Integer())
    payments_by_type = fields.Dict(keys=fields.String(), values=fields.Integer())
    refunds_count = fields.Integer()
