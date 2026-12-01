"""Request/response schemas. Unknown fields are rejected (marshmallow default RAISE)."""

from __future__ import annotations

from marshmallow import Schema, fields, validate

from insureflow_common.pagination import PageQuerySchema, page_schema

PHONE = validate.Regexp(r"^\+?[0-9]{10,15}$", error="must be 10-15 digits, optionally prefixed with +")
ROLES = ("CLIENT", "AGENT", "ADMIN")


class RegisterSchema(Schema):
    email = fields.Email(required=True, validate=validate.Length(max=254))
    password = fields.String(required=True, load_only=True, validate=validate.Length(min=1, max=128))
    full_name = fields.String(required=True, validate=validate.Length(min=2, max=120))
    phone = fields.String(load_default=None, allow_none=True, validate=PHONE)


class LoginSchema(Schema):
    email = fields.Email(required=True, validate=validate.Length(max=254))
    password = fields.String(required=True, load_only=True, validate=validate.Length(min=1, max=128))


class UserSchema(Schema):
    id = fields.UUID(dump_only=True)
    email = fields.String(dump_only=True)
    full_name = fields.String(dump_only=True)
    phone = fields.String(dump_only=True, allow_none=True)
    role = fields.String(dump_only=True)
    is_active = fields.Boolean(dump_only=True)
    created_at = fields.DateTime(dump_only=True)
    last_login_at = fields.DateTime(dump_only=True, allow_none=True)


class TokenResponseSchema(Schema):
    access_token = fields.String()
    token_type = fields.String()
    expires_in = fields.Integer()
    user = fields.Nested(UserSchema)


class ChangePasswordSchema(Schema):
    current_password = fields.String(required=True, load_only=True, validate=validate.Length(min=1, max=128))
    new_password = fields.String(required=True, load_only=True, validate=validate.Length(min=1, max=128))


class UserCreateSchema(RegisterSchema):
    role = fields.String(required=True, validate=validate.OneOf(ROLES))


class UserUpdateSchema(Schema):
    is_active = fields.Boolean()
    full_name = fields.String(validate=validate.Length(min=2, max=120))
    phone = fields.String(allow_none=True, validate=PHONE)
    new_password = fields.String(load_only=True, validate=validate.Length(min=1, max=128))


class UserListQuerySchema(PageQuerySchema):
    role = fields.String(validate=validate.OneOf(ROLES))
    is_active = fields.Boolean()
    q = fields.String(validate=validate.Length(min=1, max=100))


UserPageSchema = page_schema(UserSchema, "UserPage")


class ServiceTokenRequestSchema(Schema):
    client_id = fields.String(required=True, validate=validate.Length(min=1, max=64))
    client_secret = fields.String(required=True, load_only=True, validate=validate.Length(min=1, max=256))


class ServiceTokenResponseSchema(Schema):
    access_token = fields.String()
    token_type = fields.String()
    expires_in = fields.Integer()


class InternalUserSchema(Schema):
    id = fields.UUID()
    email = fields.String()
    full_name = fields.String()
    phone = fields.String(allow_none=True)
    role = fields.String()
    is_active = fields.Boolean()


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


AuditPageSchema = page_schema(AuditEntrySchema, "IdentityAuditPage")


class StatsSchema(Schema):
    users_total = fields.Integer()
    active = fields.Integer()
    inactive = fields.Integer()
    locked = fields.Integer()
    by_role = fields.Dict(keys=fields.String(), values=fields.Integer())
    registrations_last_30_days = fields.Integer()
