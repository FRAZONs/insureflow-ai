"""Request/response schemas. Unknown fields are rejected (marshmallow default RAISE)."""

from __future__ import annotations

from marshmallow import Schema, ValidationError, fields, validate, validates_schema

from insureflow_common.pagination import PageQuerySchema, page_schema

from ..domain.policy_rules import LINES
from ..domain.policy_state import STATUSES

MAX_PAISE = 10**15


def money(amount: int | None, currency: str = "INR") -> dict | None:
    return None if amount is None else {"amount": int(amount), "currency": currency}


class MoneySchema(Schema):
    amount = fields.Integer(required=True, strict=True, validate=validate.Range(min=0, max=MAX_PAISE))
    currency = fields.String(required=True, validate=validate.OneOf(["INR"]))


# --------------------------------------------------------------------------- products

_TEXT_ITEM = fields.String(validate=validate.Length(min=1, max=200))


class ProductBaseSchema(Schema):
    name = fields.String(required=True, validate=validate.Length(min=2, max=120))
    line = fields.String(required=True, validate=validate.OneOf(LINES))
    description = fields.String(load_default="", validate=validate.Length(max=2000))
    min_sum_insured = fields.Nested(MoneySchema, required=True)
    max_sum_insured = fields.Nested(MoneySchema, required=True)
    term_options_years = fields.List(
        fields.Integer(strict=True, validate=validate.Range(min=1, max=40)),
        required=True,
        validate=validate.Length(min=1, max=10),
    )
    min_entry_age = fields.Integer(required=True, strict=True, validate=validate.Range(min=0, max=100))
    max_entry_age = fields.Integer(required=True, strict=True, validate=validate.Range(min=0, max=100))
    features = fields.List(_TEXT_ITEM, load_default=list, validate=validate.Length(max=30))
    exclusions = fields.List(_TEXT_ITEM, load_default=list, validate=validate.Length(max=30))
    is_active = fields.Boolean(load_default=True)

    @validates_schema
    def _bounds(self, data, **_kwargs):
        lo, hi = data.get("min_sum_insured"), data.get("max_sum_insured")
        if lo and hi and lo["amount"] > hi["amount"]:
            raise ValidationError("must be greater than or equal to min_sum_insured", "max_sum_insured")
        if "min_entry_age" in data and "max_entry_age" in data and data["min_entry_age"] > data["max_entry_age"]:
            raise ValidationError("must be greater than or equal to min_entry_age", "max_entry_age")
        terms = data.get("term_options_years")
        if terms and len(set(terms)) != len(terms):
            raise ValidationError("must not contain duplicates", "term_options_years")


class ProductCreateSchema(ProductBaseSchema):
    code = fields.String(
        required=True,
        validate=[validate.Length(min=3, max=40), validate.Regexp(r"^[A-Z][A-Z0-9_]*$", error="must be UPPER_SNAKE")],
    )


class ProductReplaceSchema(ProductBaseSchema):
    """PUT: full replacement of every field except the immutable ``code``."""


class ProductPatchSchema(ProductBaseSchema):
    """PATCH: any subset of fields (deactivate with ``{"is_active": false}``, FR-POL-02).

    Load it with ``partial=True``: missing fields are skipped (no load_default applied).
    """


class ProductSchema(Schema):
    id = fields.UUID()
    code = fields.String()
    name = fields.String()
    line = fields.String()
    description = fields.String()
    min_sum_insured = fields.Method("_min")
    max_sum_insured = fields.Method("_max")
    term_options_years = fields.List(fields.Integer())
    min_entry_age = fields.Integer()
    max_entry_age = fields.Integer()
    features = fields.List(fields.String())
    exclusions = fields.List(fields.String())
    is_active = fields.Boolean()

    def _min(self, obj):
        return money(obj.min_sum_insured_amount, obj.currency)

    def _max(self, obj):
        return money(obj.max_sum_insured_amount, obj.currency)


class ProductQuerySchema(PageQuerySchema):
    line = fields.String(validate=validate.OneOf(LINES))
    active = fields.Boolean()


ProductPageSchema = page_schema(ProductSchema, "ProductPage")


# --------------------------------------------------------------------------- policies


class PolicyCreateSchema(Schema):
    quote_id = fields.UUID(required=True)


class PolicyDecisionSchema(Schema):
    decision = fields.String(required=True, validate=validate.OneOf(["APPROVE", "REJECT"]))
    reason = fields.String(load_default=None, allow_none=True, validate=validate.Length(min=1, max=500))


class PolicyCancelSchema(Schema):
    reason = fields.String(required=True, validate=validate.Length(min=3, max=500))


class PolicyQuerySchema(PageQuerySchema):
    status = fields.String(validate=validate.OneOf(STATUSES))
    line = fields.String(validate=validate.OneOf(LINES))
    customer_id = fields.UUID()


class PolicySchema(Schema):
    id = fields.UUID()
    policy_number = fields.String(allow_none=True)
    customer_id = fields.UUID()
    quote_id = fields.UUID()
    product_code = fields.String()
    product_name = fields.String(allow_none=True)
    product_line = fields.String()
    status = fields.String()
    sum_insured = fields.Method("_sum_insured")
    premium = fields.Method("_premium")
    amount_due = fields.Method("_amount_due")
    term_years = fields.Integer()
    start_date = fields.Date(allow_none=True)
    end_date = fields.Date(allow_none=True)
    decision = fields.String()
    decision_reasons = fields.List(fields.String())
    review_reason = fields.String(allow_none=True)
    cancellation_reason = fields.String(allow_none=True)
    cancelled_at = fields.DateTime(allow_none=True)
    activated_at = fields.DateTime(allow_none=True)
    version = fields.Integer()
    created_at = fields.DateTime()
    updated_at = fields.DateTime()

    def _sum_insured(self, obj):
        return money(obj.sum_insured_amount, obj.currency)

    def _premium(self, obj):
        return money(obj.premium_amount, obj.currency)

    def _amount_due(self, obj):
        return money(obj.premium_amount if obj.status == "PENDING_PAYMENT" else 0, obj.currency)


PolicyPageSchema = page_schema(PolicySchema, "PolicyPage")


class InternalPolicySchema(Schema):
    """Exact shape of GET /internal/policies/{id} (docs/CONTRACTS.md §3)."""

    id = fields.UUID()
    policy_number = fields.String(allow_none=True)
    customer_id = fields.UUID()
    product_code = fields.String()
    product_line = fields.String()
    status = fields.String()
    sum_insured = fields.Method("_sum_insured")
    premium = fields.Method("_premium")
    term_years = fields.Integer()
    start_date = fields.Date(allow_none=True)
    end_date = fields.Date(allow_none=True)
    quote_id = fields.UUID()

    def _sum_insured(self, obj):
        return money(obj.sum_insured_amount, obj.currency)

    def _premium(self, obj):
        return money(obj.premium_amount, obj.currency)


# --------------------------------------------------------------------------- admin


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


AuditPageSchema = page_schema(AuditEntrySchema, "PolicyAuditPage")


class StatsSchema(Schema):
    policies_total = fields.Integer()
    by_status = fields.Dict(keys=fields.String(), values=fields.Integer())
    by_line = fields.Dict(keys=fields.String(), values=fields.Integer())
    active_sum_insured = fields.Nested(MoneySchema)
    active_premium = fields.Nested(MoneySchema)
    products_total = fields.Integer()
    products_active = fields.Integer()
