"""User administration endpoints (FR-ID-07/08/12, FR-ADM-04). ADMIN only."""

from __future__ import annotations

from flask_smorest import Blueprint

from insureflow_common.auth import current_principal, require_roles

from ..schemas import UserCreateSchema, UserListQuerySchema, UserPageSchema, UserSchema, UserUpdateSchema
from ..services import users_service

blp = Blueprint("users", __name__, url_prefix="/api/users", description="User administration")


@blp.route("", methods=["GET"])
@require_roles("ADMIN")
@blp.arguments(UserListQuerySchema, location="query")
@blp.response(200, UserPageSchema)
def list_users(query):
    return users_service.list_users(
        query["page"], query["per_page"], query.get("role"), query.get("is_active"), query.get("q")
    )


@blp.route("", methods=["POST"])
@require_roles("ADMIN")
@blp.arguments(UserCreateSchema)
@blp.response(201, UserSchema)
def create_user(data):
    """Create a CLIENT, AGENT or ADMIN account."""
    return users_service.admin_create_user(data)


@blp.route("/<uuid:user_id>", methods=["GET"])
@require_roles("ADMIN")
@blp.response(200, UserSchema)
def get_user(user_id):
    return users_service.get_user(user_id)


@blp.route("/<uuid:user_id>", methods=["PATCH"])
@require_roles("ADMIN")
@blp.arguments(UserUpdateSchema)
@blp.response(200, UserSchema)
def update_user(data, user_id):
    """Activate/deactivate, edit, or reset the password of a user."""
    return users_service.admin_update_user(current_principal().sub, user_id, data)
