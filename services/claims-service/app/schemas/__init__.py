"""Request/response schemas. Unknown fields are rejected (marshmallow default RAISE)."""

from __future__ import annotations

from flask_smorest.fields import Upload
from marshmallow import Schema, ValidationError, fields, validate, validates_schema

from insureflow_common.pagination import PageQuerySchema, page_schema

from ..domain.claim_state import MAX_COMMENT_LENGTH, STATUSES

MAX_AMOUNT = 10**13  # paise; far above any sum insured, keeps values in BIGINT range
MAX_DESCRIPTION_LENGTH = 2000
CLAIM_TYPES = (
    "HOSPITALIZATION",
    "OUTPATIENT",
    "ACCIDENT",
    "DEATH",
    "DISABILITY",
    "CRITICAL_ILLNESS",
    "VEHICLE_DAMAGE",
    "THEFT",
    "THIRD_PARTY",
    "TRIP_CANCELLATION",
    "BAGGAGE_LOSS",
    "OTHER",
)
DOCUMENT_TYPES = ("MEDICAL_BILL", "DISCHARGE_SUMMARY", "PRESCRIPTION", "POLICE_REPORT", "PHOTO", "INVOICE", "OTHER")


class MoneySchema(Schema):
    amount = fields.Integer(required=True, strict=True, validate=validate.Range(min=1, max=MAX_AMOUNT))
    currency = fields.String(required=True, validate=validate.OneOf(("INR",)))


class MoneyOutSchema(Schema):
    amount = fields.Integer()
    currency = fields.String()


class ClaimCreateSchema(Schema):
    policy_id = fields.UUID(required=True)
    claim_type = fields.String(required=True, validate=validate.OneOf(CLAIM_TYPES))
    incident_date = fields.Date(required=True)
    description = fields.String(required=True, validate=validate.Length(min=10, max=MAX_DESCRIPTION_LENGTH))
    claimed_amount = fields.Nested(MoneySchema, required=True)


class ClaimUpdateSchema(Schema):
    description = fields.String(validate=validate.Length(min=10, max=MAX_DESCRIPTION_LENGTH))
    claimed_amount = fields.Nested(MoneySchema)

    @validates_schema
    def _not_empty(self, data, **kwargs):
        if not data:
            raise ValidationError("Provide description and/or claimed_amount.", field_name="_schema")


class StatusChangeSchema(Schema):
    status = fields.String(required=True, validate=validate.OneOf(STATUSES))
    comment = fields.String(load_default=None, allow_none=True, validate=validate.Length(max=MAX_COMMENT_LENGTH))
    approved_amount = fields.Nested(MoneySchema, load_default=None, allow_none=True)


class HistorySchema(Schema):
    id = fields.UUID()
    from_status = fields.String(allow_none=True)
    to_status = fields.String()
    actor_id = fields.String(allow_none=True)
    actor_role = fields.String(allow_none=True)
    comment = fields.String(allow_none=True)
    at = fields.DateTime()


class DocumentSchema(Schema):
    id = fields.UUID()
    claim_id = fields.UUID()
    document_type = fields.String()
    original_filename = fields.String()
    mime_type = fields.String()
    size_bytes = fields.Integer()
    uploaded_by = fields.String()
    created_at = fields.DateTime()


class ClaimSchema(Schema):
    id = fields.UUID()
    claim_number = fields.String()
    customer_id = fields.UUID()
    policy_id = fields.UUID()
    policy_number = fields.String(allow_none=True)
    claim_type = fields.String()
    incident_date = fields.Date()
    description = fields.String()
    claimed_amount = fields.Nested(MoneyOutSchema, attribute="claimed_money")
    approved_amount = fields.Nested(MoneyOutSchema, attribute="approved_money", allow_none=True)
    status = fields.String()
    decision_comment = fields.String(allow_none=True)
    decided_at = fields.DateTime(allow_none=True)
    settled_at = fields.DateTime(allow_none=True)
    version = fields.Integer()
    created_at = fields.DateTime()
    updated_at = fields.DateTime()


class ClaimDetailSchema(ClaimSchema):
    history = fields.List(fields.Nested(HistorySchema))
    documents = fields.List(fields.Nested(DocumentSchema))


ClaimPageSchema = page_schema(ClaimSchema, "ClaimPage")


class ClaimListQuerySchema(PageQuerySchema):
    status = fields.String(validate=validate.OneOf(STATUSES))
    from_ = fields.Date(data_key="from")
    to = fields.Date()
    policy_id = fields.UUID()


class CustomerClaimsQuerySchema(PageQuerySchema):
    status = fields.String(validate=validate.OneOf(STATUSES))


class DocumentUploadFileSchema(Schema):
    file = Upload(required=True)


class DocumentUploadFormSchema(Schema):
    document_type = fields.String(load_default="OTHER", validate=validate.OneOf(DOCUMENT_TYPES))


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


AuditPageSchema = page_schema(AuditEntrySchema, "ClaimsAuditPage")


class StatsSchema(Schema):
    claims_total = fields.Integer()
    by_status = fields.Dict(keys=fields.String(), values=fields.Integer())
    pending_review = fields.Integer()
    total_claimed = fields.Nested(MoneyOutSchema)
    total_approved = fields.Nested(MoneyOutSchema)
    approval_rate = fields.Float(allow_none=True)


# --------------------------------------------------------------------------- internal: AI review material (ADR-22)


class ReviewClaimSchema(Schema):
    id = fields.String()
    claim_number = fields.String()
    claim_type = fields.String()
    incident_date = fields.String()
    description = fields.String()
    claimed_amount = fields.Nested(MoneyOutSchema)
    status = fields.String()
    submitted_on = fields.String()
    version = fields.Integer()
    description_flags = fields.List(fields.String())


class ReviewPolicySchema(Schema):
    product_code = fields.String(allow_none=True)
    product_line = fields.String(allow_none=True)
    status = fields.String()
    start_date = fields.String(allow_none=True)
    end_date = fields.String(allow_none=True)
    sum_insured = fields.Nested(MoneyOutSchema)
    remaining_sum_insured = fields.Nested(MoneyOutSchema)


class ReviewProblemSchema(Schema):
    field = fields.String()
    issue = fields.String()


class ReviewDocumentSchema(Schema):
    id = fields.String()
    document_type = fields.String()
    mime_type = fields.String()
    size_bytes = fields.Integer()
    uploaded_on = fields.String()


class ReviewPreviousClaimSchema(Schema):
    same_policy = fields.Boolean()
    claim_type = fields.String()
    incident_date = fields.String()
    status = fields.String()
    claimed_amount = fields.Nested(MoneyOutSchema)
    approved_amount = fields.Nested(MoneyOutSchema, allow_none=True)
    submitted_on = fields.String()


class ReviewPreviousClaimsSchema(Schema):
    count = fields.Integer()
    by_status = fields.Dict(keys=fields.String(), values=fields.Integer())
    recent = fields.List(fields.Nested(ReviewPreviousClaimSchema))


class ReviewBundleSchema(Schema):
    claim = fields.Nested(ReviewClaimSchema)
    policy = fields.Nested(ReviewPolicySchema, allow_none=True)
    eligibility_problems = fields.List(fields.Nested(ReviewProblemSchema))
    documents = fields.List(fields.Nested(ReviewDocumentSchema))
    previous_claims = fields.Nested(ReviewPreviousClaimsSchema)
    timeline = fields.Nested(lambda: ClaimTimelineSchema())


class ClaimTimelineSchema(Schema):
    policy_start = fields.String(allow_none=True)
    policy_end = fields.String(allow_none=True)
    incident_date = fields.String()
    policy_day_of_incident = fields.Integer(allow_none=True)
    days_incident_to_submission = fields.Integer()
    claims_on_policy = fields.Integer()
    approved_on_policy = fields.Integer(metadata={"description": "paise"})


class ClaimSignalSchema(Schema):
    code = fields.String()
    label = fields.String()
    detail = fields.String()
    severity = fields.String(metadata={"description": "INFO or WARN"})


class ClaimInsightsSchema(Schema):
    claim_id = fields.String()
    timeline = fields.Nested(ClaimTimelineSchema)
    signals = fields.List(fields.Nested(ClaimSignalSchema))
    text_flags = fields.List(fields.String())
    note = fields.String()
