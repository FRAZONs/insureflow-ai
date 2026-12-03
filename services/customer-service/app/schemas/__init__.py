"""Request/response schemas. Unknown fields are rejected (marshmallow default RAISE)."""

from __future__ import annotations

from marshmallow import Schema, ValidationError, fields, validate

from insureflow_common import patterns
from insureflow_common.pagination import PageQuerySchema, page_schema

from ..domain.rules import ACCEPTED_DOC_TYPES, GENDERS, INCOME_BANDS, KYC_DECISIONS, KYC_STATUSES


def _phone(value: str) -> None:
    """Indian mobile or an international number with its country code (insureflow_common.patterns)."""
    issue = patterns.phone_issue(value)
    if issue:
        raise ValidationError(issue)


PHONE = _phone
PINCODE = validate.Regexp(r"^[1-9][0-9]{5}$", error="must be a 6-digit Indian PIN code")


class AddressSchema(Schema):
    line1 = fields.String(required=True, validate=validate.Length(min=1, max=200))
    line2 = fields.String(load_default=None, allow_none=True, validate=validate.Length(max=200))
    city = fields.String(required=True, validate=validate.Length(min=1, max=100))
    state = fields.String(required=True, validate=validate.Length(min=1, max=100))
    pincode = fields.String(required=True, validate=PINCODE)


class CustomerInputSchema(Schema):
    """POST and PUT body (all fields). PATCH uses the same schema with ``partial=True``."""

    full_name = fields.String(required=True, validate=validate.Length(min=2, max=120))
    email = fields.Email(required=True, validate=validate.Length(max=254))
    phone = fields.String(required=True, validate=PHONE)
    date_of_birth = fields.Date(required=True)
    gender = fields.String(required=True, validate=validate.OneOf(GENDERS))
    smoker = fields.Boolean(required=True)
    annual_income_band = fields.String(required=True, validate=validate.OneOf(INCOME_BANDS))
    occupation = fields.String(load_default=None, allow_none=True, validate=validate.Length(max=100))
    address = fields.Nested(AddressSchema, required=True)


class CustomerPatchSchema(CustomerInputSchema):
    """PATCH body: any subset of the profile fields (load with ``partial=True``) (FR-CUS-10)."""


class CustomerSchema(Schema):
    id = fields.UUID(dump_only=True)
    full_name = fields.String(dump_only=True)
    email = fields.String(dump_only=True)
    phone = fields.String(dump_only=True)
    date_of_birth = fields.Date(dump_only=True)
    age = fields.Integer(dump_only=True)
    gender = fields.String(dump_only=True)
    smoker = fields.Boolean(dump_only=True)
    annual_income_band = fields.String(dump_only=True)
    occupation = fields.String(dump_only=True, allow_none=True)
    address = fields.Nested(AddressSchema, dump_only=True, allow_none=True)
    kyc_status = fields.String(dump_only=True)
    kyc_rejection_reason = fields.String(dump_only=True, allow_none=True)
    kyc_reviewed_at = fields.DateTime(dump_only=True, allow_none=True)
    assigned_agent_id = fields.UUID(dump_only=True, allow_none=True)
    created_at = fields.DateTime(dump_only=True)
    updated_at = fields.DateTime(dump_only=True)


CustomerPageSchema = page_schema(CustomerSchema, "CustomerPage")


class CustomerListQuerySchema(PageQuerySchema):
    kyc_status = fields.String(validate=validate.OneOf(KYC_STATUSES))
    q = fields.String(validate=validate.Length(min=1, max=100))
    created_from = fields.Date()
    created_to = fields.Date()


class DocumentUploadFormSchema(Schema):
    doc_type = fields.String(required=True, validate=validate.OneOf(ACCEPTED_DOC_TYPES))
    id_number = fields.String(validate=validate.Length(min=4, max=32), load_only=True)


class DocumentFileSchema(Schema):
    file = fields.Raw(required=True, metadata={"type": "string", "format": "binary"})


class DocumentSchema(Schema):
    id = fields.UUID(dump_only=True)
    customer_id = fields.UUID(dump_only=True)
    doc_type = fields.String(dump_only=True)
    id_number_masked = fields.String(dump_only=True, allow_none=True)
    mime_type = fields.String(dump_only=True)
    size_bytes = fields.Integer(dump_only=True)
    original_filename = fields.String(dump_only=True, allow_none=True)
    created_at = fields.DateTime(dump_only=True)


class DocumentListSchema(Schema):
    items = fields.List(fields.Nested(DocumentSchema))


class KycDecisionSchema(Schema):
    status = fields.String(required=True, validate=validate.OneOf(KYC_DECISIONS))
    reason = fields.String(load_default=None, allow_none=True, validate=validate.Length(min=1, max=500))


class AgentAssignmentSchema(Schema):
    agent_id = fields.UUID(required=True, allow_none=True)


class CustomerSummarySchema(Schema):
    """CONTRACTS.md §3 internal summary (exact shape)."""

    id = fields.UUID()
    full_name = fields.String()
    email = fields.String()
    kyc_status = fields.String()
    date_of_birth = fields.Date()
    age = fields.Integer()
    gender = fields.String()
    smoker = fields.Boolean()
    annual_income_band = fields.String()
    occupation = fields.String(allow_none=True)
    assigned_agent_id = fields.UUID(allow_none=True)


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


AuditPageSchema = page_schema(AuditEntrySchema, "CustomerAuditPage")


class StatsSchema(Schema):
    customers_total = fields.Integer()
    by_kyc_status = fields.Dict(keys=fields.String(), values=fields.Integer())
    new_last_30_days = fields.Integer()
    unassigned = fields.Integer()


class KycBundleAddressSchema(Schema):
    line1 = fields.String()
    line2 = fields.String(allow_none=True)
    city = fields.String()
    state = fields.String()
    pincode = fields.String()


class KycBundleCustomerSchema(Schema):
    id = fields.String()
    full_name = fields.String()
    date_of_birth = fields.String()
    kyc_status = fields.String()
    address = fields.Nested(KycBundleAddressSchema, allow_none=True)


class KycBundleDocumentSchema(Schema):
    id = fields.String()
    doc_type = fields.String()
    id_number_masked = fields.String(allow_none=True)
    mime_type = fields.String()
    size_bytes = fields.Integer()
    uploaded_on = fields.String()


class KycBundleSchema(Schema):
    """FR-AI-16 (ADR-23): identity fields to match and the document list; no gender, contact or income."""

    customer = fields.Nested(KycBundleCustomerSchema)
    documents = fields.List(fields.Nested(KycBundleDocumentSchema))
