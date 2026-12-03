"""Marshmallow schemas (unknown fields are rejected)."""

from __future__ import annotations

from marshmallow import Schema, ValidationError, fields, validate

from insureflow_common.pagination import PageQuerySchema, page_schema


def _not_blank(value: str) -> None:
    if not value.strip():
        raise ValidationError("must not be blank")


class MessageInSchema(Schema):
    content = fields.String(required=True, validate=[validate.Length(min=1, max=2000), _not_blank])


class ConversationCreatedSchema(Schema):
    id = fields.String()
    title = fields.String(allow_none=True)
    created_at = fields.String()


class ConversationListItemSchema(Schema):
    id = fields.String()
    title = fields.String(allow_none=True)
    updated_at = fields.String()


ConversationPageSchema = page_schema(ConversationListItemSchema, "ConversationPage")


class PendingActionSchema(Schema):
    action_id = fields.String()
    tool = fields.String()
    summary = fields.String()
    expires_at = fields.String()


class MessageOutSchema(Schema):
    id = fields.String()
    role = fields.String()
    content = fields.String()
    cards = fields.List(fields.Dict())
    created_at = fields.String()


class ConversationDetailSchema(Schema):
    id = fields.String()
    title = fields.String(allow_none=True)
    created_at = fields.String()
    messages = fields.List(fields.Nested(MessageOutSchema))
    pending_actions = fields.List(fields.Nested(PendingActionSchema))


class ToolInfoSchema(Schema):
    name = fields.String()
    tier = fields.String()


class InfoSchema(Schema):
    mode = fields.String()
    provider = fields.String()
    model = fields.String(allow_none=True)
    suggested_prompts = fields.List(fields.String())
    tools = fields.List(fields.Nested(ToolInfoSchema))


class ConfirmResponseSchema(Schema):
    status = fields.String()
    summary = fields.String()
    cards = fields.List(fields.Dict())
    link = fields.Dict(allow_none=True)
    message = fields.Dict()


class RejectResponseSchema(Schema):
    status = fields.String()


class AuditQuerySchema(PageQuerySchema):
    tool = fields.String(validate=validate.Length(max=64))
    user_id = fields.String(validate=validate.Length(max=64))


class AuditRowSchema(Schema):
    id = fields.String()
    user_id = fields.String()
    role = fields.String()
    conversation_id = fields.String(allow_none=True)
    tool = fields.String()
    args = fields.Dict()
    outcome = fields.String()
    status_code = fields.Integer(allow_none=True)
    latency_ms = fields.Integer(allow_none=True)
    confirmation_id = fields.String(allow_none=True)
    request_id = fields.String(allow_none=True)
    created_at = fields.String()


AuditPageSchema = page_schema(AuditRowSchema, "AgentAuditPage")


class StatsSchema(Schema):
    conversations_total = fields.Integer()
    messages_total = fields.Integer()
    tool_calls_total = fields.Integer()
    tool_calls_by_tool = fields.Dict(keys=fields.String(), values=fields.Integer())
    confirmations = fields.Dict(keys=fields.String(), values=fields.Integer())


# --------------------------------------------------------------------------- AI claim review (FR-AI-13)


class MoneySchema(Schema):
    amount = fields.Integer()
    currency = fields.String()


class ReviewFindingSchema(Schema):
    type = fields.String()
    text = fields.String()
    evidence = fields.List(fields.String())


class ReviewRuleCheckSchema(Schema):
    id = fields.String()
    label = fields.String()
    status = fields.String()
    detail = fields.String()
    blocking = fields.Boolean()


class ReviewFigureSchema(Schema):
    document = fields.String()
    label = fields.String()
    amount_rupees = fields.Float()


class ReviewDocumentSchema(Schema):
    ref = fields.String()
    id = fields.String()
    document_type = fields.String()
    mime_type = fields.String()
    read = fields.Boolean()
    skipped_reason = fields.String(allow_none=True)


class ReviewSourceSchema(Schema):
    citation = fields.String()
    title = fields.String()
    section = fields.String(allow_none=True)
    version = fields.String()


class ClaimReviewSchema(Schema):
    id = fields.String()
    claim_id = fields.String()
    claim_number = fields.String(allow_none=True)
    status = fields.String()
    recommendation = fields.String(allow_none=True)
    confidence = fields.String(allow_none=True)
    summary = fields.String(allow_none=True)
    suggested_amount = fields.Nested(MoneySchema, allow_none=True)
    findings = fields.List(fields.Nested(ReviewFindingSchema))
    rule_checks = fields.List(fields.Nested(ReviewRuleCheckSchema))
    extracted_figures = fields.List(fields.Nested(ReviewFigureSchema))
    missing_documents = fields.List(fields.String())
    documents = fields.List(fields.Nested(ReviewDocumentSchema))
    sources = fields.List(fields.Nested(ReviewSourceSchema))
    guard_notes = fields.List(fields.String())
    mode = fields.String()
    model = fields.String(allow_none=True)
    trigger = fields.String()
    error_code = fields.String(allow_none=True)
    advisory = fields.String()
    created_at = fields.String()


class ClaimReviewHistoryItemSchema(Schema):
    id = fields.String()
    status = fields.String()
    recommendation = fields.String(allow_none=True)
    mode = fields.String()
    trigger = fields.String()
    created_at = fields.String()


class ClaimReviewPendingSchema(Schema):
    trigger = fields.String()
    due_at = fields.String()
    attempts = fields.Integer()
    last_error = fields.String(allow_none=True)


class ClaimReviewStateSchema(Schema):
    claim_id = fields.String()
    latest = fields.Nested(ClaimReviewSchema, allow_none=True)
    history = fields.List(fields.Nested(ClaimReviewHistoryItemSchema))
    pending = fields.Nested(ClaimReviewPendingSchema, allow_none=True)


class KycDocumentSeenSchema(Schema):
    type_seen = fields.String()
    name_match = fields.String()
    dob_match = fields.String()
    address_match = fields.String()
    number_last4 = fields.String(allow_none=True)
    expiry_date = fields.String(allow_none=True)
    edit_signs = fields.List(fields.String())
    legible = fields.Boolean()


class KycReviewDocumentSchema(ReviewDocumentSchema):
    seen = fields.Nested(KycDocumentSeenSchema, allow_none=True)


class KycReviewSchema(Schema):
    id = fields.String()
    customer_id = fields.String()
    status = fields.String()
    recommendation = fields.String(allow_none=True)
    confidence = fields.String(allow_none=True)
    summary = fields.String(allow_none=True)
    findings = fields.List(fields.Nested(ReviewFindingSchema))
    rule_checks = fields.List(fields.Nested(ReviewRuleCheckSchema))
    documents = fields.List(fields.Nested(KycReviewDocumentSchema))
    sources = fields.List(fields.Nested(ReviewSourceSchema))
    guard_notes = fields.List(fields.String())
    mode = fields.String()
    model = fields.String(allow_none=True)
    trigger = fields.String()
    error_code = fields.String(allow_none=True)
    advisory = fields.String()
    created_at = fields.String()


class KycReviewStateSchema(Schema):
    customer_id = fields.String()
    latest = fields.Nested(KycReviewSchema, allow_none=True)
    history = fields.List(fields.Nested(ClaimReviewHistoryItemSchema))
    pending = fields.Nested(ClaimReviewPendingSchema, allow_none=True)


class PolicyTermsQuerySchema(Schema):
    product_code = fields.String(required=True, validate=[validate.Length(max=64), validate.Regexp(r"^[A-Z0-9_]+$")])
    start_date = fields.Date(required=True)


class ClaimTimingSchema(Schema):
    product_code = fields.String()
    policy_start = fields.String()
    initial_waiting_days = fields.Integer()
    accident_claims_from = fields.String()
    illness_claims_from = fields.String()
    source = fields.String()
    note = fields.String()
