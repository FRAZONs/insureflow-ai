"""Public authentication endpoints (FR-ID-01..06, FR-ID-10)."""

from __future__ import annotations

import json
import uuid

from flask import after_this_request, current_app, jsonify, request
from flask_smorest import Blueprint
from jwt.algorithms import RSAAlgorithm

from insureflow_common.auth import current_principal, key_id, public, require_auth

from ..schemas import ChangePasswordSchema, LoginSchema, RegisterSchema, TokenResponseSchema, UserSchema
from ..services import auth_service, users_service

blp = Blueprint("auth", __name__, url_prefix="/api/auth", description="Registration, login and tokens")

REFRESH_COOKIE = "if_refresh"
COOKIE_PATH = "/api/auth"


def _token_response(tokens: auth_service.IssuedTokens) -> dict:
    max_age = current_app.config["JWT_REFRESH_TTL_SECONDS"]

    @after_this_request
    def _set_cookie(response):
        response.set_cookie(
            REFRESH_COOKIE,
            tokens.refresh_token,
            max_age=max_age,
            httponly=True,
            secure=current_app.config["COOKIE_SECURE"],
            samesite="Strict",
            path=COOKIE_PATH,
        )
        return response

    return {
        "access_token": tokens.access_token,
        "token_type": "Bearer",
        "expires_in": tokens.expires_in,
        "user": tokens.user,
    }


def _clear_cookie() -> None:
    @after_this_request
    def _delete(response):
        response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH, samesite="Strict")
        return response


@blp.route("/register", methods=["POST"])
@public
@blp.arguments(RegisterSchema)
@blp.response(201, UserSchema)
def register(data):
    """Self-register as a CLIENT."""
    return auth_service.register(data["email"], data["password"], data["full_name"], data.get("phone"))


@blp.route("/login", methods=["POST"])
@public
@blp.arguments(LoginSchema)
@blp.response(200, TokenResponseSchema)
def login(data):
    """Exchange credentials for an access token (body) and a refresh token (httpOnly cookie)."""
    return _token_response(auth_service.login(data["email"], data["password"]))


@blp.route("/refresh", methods=["POST"])
@public
@blp.response(200, TokenResponseSchema)
def refresh():
    """Rotate the refresh cookie and issue a new access token."""
    try:
        return _token_response(auth_service.refresh(request.cookies.get(REFRESH_COOKIE)))
    except Exception:
        _clear_cookie()
        raise


@blp.route("/logout", methods=["POST"])
@require_auth
@blp.response(204)
def logout():
    """Revoke the current session's refresh-token family."""
    auth_service.logout(current_principal().sub, request.cookies.get(REFRESH_COOKIE))
    _clear_cookie()


@blp.route("/me", methods=["GET"])
@require_auth
@blp.response(200, UserSchema)
def me():
    return users_service.get_user(uuid.UUID(current_principal().sub))


@blp.route("/me/password", methods=["PUT"])
@require_auth
@blp.arguments(ChangePasswordSchema)
@blp.response(204)
def change_password(data):
    auth_service.change_password(current_principal().sub, data["current_password"], data["new_password"])
    _clear_cookie()


@blp.route("/.well-known/jwks.json", methods=["GET"])
@public
def jwks():
    """Public signing keys used by every service to verify access tokens (FR-ID-10)."""
    public_pem = current_app.config["JWT_PUBLIC_KEY"]
    from cryptography.hazmat.primitives import serialization

    jwk = json.loads(RSAAlgorithm.to_jwk(serialization.load_pem_public_key(public_pem.encode())))
    jwk.update({"kid": key_id(public_pem), "use": "sig", "alg": "RS256"})
    response = jsonify(keys=[jwk])
    response.headers["Cache-Control"] = "public, max-age=300"
    return response
