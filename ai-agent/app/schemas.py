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
