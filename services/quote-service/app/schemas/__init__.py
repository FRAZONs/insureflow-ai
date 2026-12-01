"""Request/response schemas. Unknown fields are rejected (marshmallow default RAISE)."""

from __future__ import annotations

from datetime import UTC, datetime

from marshmallow import Schema, fields, validate

from insureflow_common.pagination import PageQuerySchema, page_schema

from ..domain.pricing import DISCLAIMER, LINES, REGIONS
from ..domain.states import STATUSES
from ..domain.underwriting import DECISIONS

MAX_AMOUNT = 10**13  # paise (INR 1,000 crore): far above any product bound
PRODUCT_CODE = validate.Regexp(r"^[A-Z0-9_]{2,64}$", error="must be 2-64 characters of A-Z, 0-9 or _")


class UTCDateTime(fields.DateTime):
    """ISO-8601 UTC with a ``Z`` suffix (skill.md §5.1)."""

    def _serialize(self, value, attr, obj, **kwargs):
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class MoneySchema(Schema):
    amount = fields.Integer(required=True, strict=True, validate=validate.Range(min=1, max=MAX_AMOUNT))
    currency = fields.String(required=True, validate=validate.OneOf(["INR"]))


class MoneyOutSchema(Schema):
    amount = fields.Integer()
    currency = fields.String()


class RiskInputsSchema(Schema):
    date_of_birth = fields.Date(validate=validate.Range(min=datetime(1900, 1, 1).date()))
    smoker = fields.Boolean()
    gender = fields.String(validate=validate.OneOf(["MALE", "FEMALE", "OTHER"]))
    vehicle_age_years = fields.Integer(strict=True, validate=validate.Range(min=0, max=50))
    trip_days = fields.Integer(strict=True, validate=validate.Range(min=1, max=365))
    destination_region = fields.String(validate=validate.OneOf(REGIONS))


class QuoteRequestSchema(Schema):
    product_code = fields.String(required=True, validate=PRODUCT_CODE)
    sum_insured = fields.Nested(MoneySchema, required=True)
    term_years = fields.Integer(required=True, strict=True, validate=validate.Range(min=1, max=40))
    risk_inputs = fields.Nested(RiskInputsSchema, load_default=dict)


class CompareRequestSchema(Schema):
    product_codes = fields.List(
        fields.String(validate=PRODUCT_CODE), required=True, validate=validate.Length(min=2, max=4)
    )
    sum_insured = fields.Nested(MoneySchema, required=True)
    term_years = fields.Integer(required=True, strict=True, validate=validate.Range(min=1, max=40))
    risk_inputs = fields.Nested(RiskInputsSchema, load_default=dict)


class BreakdownItemSchema(Schema):
    factor = fields.String()
    label = fields.String()
    value = fields.String()
    effect = fields.String()


class InternalQuoteSchema(Schema):
    """Exact shape of GET /internal/quotes/{id} (docs/CONTRACTS.md §3)."""

    id = fields.UUID()
    customer_id = fields.UUID()
    product_code = fields.String()
    product_line = fields.String()
    sum_insured = fields.Nested(MoneyOutSchema)
    term_years = fields.Integer()
    premium = fields.Nested(MoneyOutSchema)
    breakdown = fields.List(fields.Nested(BreakdownItemSchema))
    decision = fields.String()
    decision_reasons = fields.List(fields.String())
    status = fields.String()
    valid_until = UTCDateTime()
    risk_inputs = fields.Dict()
    rule_version = fields.Integer()


class QuoteSchema(InternalQuoteSchema):
    profile_unverified = fields.Boolean()
    policy_id = fields.UUID(allow_none=True)
    accepted_at = UTCDateTime(allow_none=True)
    created_at = UTCDateTime()
    updated_at = UTCDateTime()
    disclaimer = fields.Function(lambda _obj: DISCLAIMER)


class QuoteListQuerySchema(PageQuerySchema):
    status = fields.String(validate=validate.OneOf(STATUSES))


QuotePageSchema = page_schema(QuoteSchema, "QuotePage")


class ConvertRequestSchema(Schema):
    policy_id = fields.UUID(required=True)


class CompareOptionSchema(Schema):
    product_code = fields.String()
    product_name = fields.String()
    product_line = fields.String()
    sum_insured = fields.Nested(MoneyOutSchema)
    term_years = fields.Integer()
    premium = fields.Nested(MoneyOutSchema)
    breakdown = fields.List(fields.Nested(BreakdownItemSchema))
    decision = fields.String(validate=validate.OneOf(DECISIONS))
    decision_reasons = fields.List(fields.String())
    coverage = fields.Dict()


class CompareResponseSchema(Schema):
    options = fields.List(fields.Nested(CompareOptionSchema))
    risk_inputs = fields.Dict()
    rule_version = fields.Integer()
    profile_unverified = fields.Boolean()
    disclaimer = fields.String()


class PricingRulesSchema(Schema):
    rule_version = fields.Integer()
    currency = fields.String()
    base_rate_paise_per_1000_inr_per_year = fields.Dict(keys=fields.String(validate=validate.OneOf(LINES)))
    age_bands = fields.List(fields.Dict())
    age_rated_lines = fields.List(fields.String())
    smoker_factors = fields.Dict()
    term_discounts = fields.List(fields.Dict())
    vehicle_age_bands = fields.List(fields.Dict())
    trip_day_bands = fields.List(fields.Dict())
    region_factors = fields.Dict()
    rounding = fields.String()
    underwriting = fields.Dict()


class AuditQuerySchema(PageQuerySchema):
    action = fields.String(validate=validate.Length(max=64))
    resource_id = fields.String(validate=validate.Length(max=64))


class AuditEntrySchema(Schema):
    id = fields.String()
    occurred_at = UTCDateTime()
    actor_id = fields.String(allow_none=True)
    actor_role = fields.String(allow_none=True)
    action = fields.String()
    resource_type = fields.String()
    resource_id = fields.String(allow_none=True)
    outcome = fields.String()
    request_id = fields.String(allow_none=True)
    details = fields.Dict()


AuditPageSchema = page_schema(AuditEntrySchema, "QuoteAuditPage")


class StatsSchema(Schema):
    quotes_total = fields.Integer()
    by_status = fields.Dict(keys=fields.String(), values=fields.Integer())
    by_decision = fields.Dict(keys=fields.String(), values=fields.Integer())
    profile_unverified = fields.Integer()
    quotes_last_30_days = fields.Integer()
    conversion_rate = fields.Float()
