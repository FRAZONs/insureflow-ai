"""Service-to-service endpoints (ADR-09). Blocked at the gateway."""

from __future__ import annotations

from flask_smorest import Blueprint

from insureflow_common.auth import public, require_service

from ..schemas import InternalUserSchema, ServiceTokenRequestSchema, ServiceTokenResponseSchema
from ..services import auth_service, users_service

blp = Blueprint("identity_internal", __name__, url_prefix="/internal", description="Internal (service-only)")


@blp.route("/auth/token", methods=["POST"])
@public  # authenticated by client credentials in the body
@blp.arguments(ServiceTokenRequestSchema)
@blp.response(200, ServiceTokenResponseSchema)
def service_token(data):
    token, ttl = auth_service.issue_service_token(data["client_id"], data["client_secret"])
    return {"access_token": token, "token_type": "Bearer", "expires_in": ttl}


@blp.route("/users/<uuid:user_id>", methods=["GET"])
@require_service
@blp.response(200, InternalUserSchema)
def get_user(user_id):
    return users_service.get_user(user_id)
