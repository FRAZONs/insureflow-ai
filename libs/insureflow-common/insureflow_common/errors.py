"""Exception hierarchy and the standard JSON error envelope (skill.md §5.4, §13)."""

from __future__ import annotations

import logging
from typing import Any

from flask import Flask, g, jsonify
from werkzeug.exceptions import HTTPException

log = logging.getLogger(__name__)


class AppError(Exception):
    status = 500
    code = "INTERNAL_ERROR"
    message = "An unexpected error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        details: list[dict[str, Any]] | None = None,
        status: int | None = None,
        headers: dict[str, str] | None = None,
    ):
        super().__init__(message or self.message)
        self.message = message or self.message
        self.code = code or self.code
        self.details = details or []
        self.status = status or self.status
        self.headers = headers or {}


class ValidationFailed(AppError):
    status, code, message = 400, "VALIDATION_ERROR", "The request is invalid."


class Unauthorized(AppError):
    status, code, message = 401, "UNAUTHORIZED", "Authentication is required."


class PaymentDeclined(AppError):
    status, code, message = 402, "PAYMENT_DECLINED", "The payment was declined."


class Forbidden(AppError):
    status, code, message = 403, "FORBIDDEN", "You do not have permission to perform this action."


class NotFound(AppError):
    status, code, message = 404, "NOT_FOUND", "The requested resource was not found."


class Conflict(AppError):
    status, code, message = 409, "CONFLICT", "The request conflicts with the current state."


class PayloadTooLarge(AppError):
    status, code, message = 413, "PAYLOAD_TOO_LARGE", "The uploaded file is too large."


class UnsupportedMediaType(AppError):
    status, code, message = 415, "UNSUPPORTED_MEDIA_TYPE", "The file type is not allowed."


class BusinessRuleViolation(AppError):
    status, code, message = 422, "BUSINESS_RULE_VIOLATION", "The request violates a business rule."


class Locked(AppError):
    status, code, message = 423, "ACCOUNT_LOCKED", "The account is temporarily locked."


class RateLimited(AppError):
    status, code, message = 429, "RATE_LIMITED", "Too many requests."


class DependencyUnavailable(AppError):
    status, code, message = 503, "DEPENDENCY_UNAVAILABLE", "A required service is temporarily unavailable."

    def __init__(self, message: str | None = None, *, retry_after: int = 30, **kwargs: Any):
        headers = kwargs.pop("headers", {}) or {}
        headers.setdefault("Retry-After", str(retry_after))
        super().__init__(message, headers=headers, **kwargs)


def error_body(code: str, message: str, details: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or [],
            "request_id": getattr(g, "request_id", None),
        }
    }


def _flatten_messages(messages: Any, prefix: str = "") -> list[dict[str, Any]]:
    """Turn marshmallow/webargs nested messages into [{field, issue}]."""
    out: list[dict[str, Any]] = []
    if isinstance(messages, dict):
        for key, value in messages.items():
            # webargs nests under the location ("json", "query", ...); drop that level.
            if not prefix and key in {"json", "query", "form", "files", "headers", "path", "view_args"}:
                out.extend(_flatten_messages(value, ""))
            else:
                out.extend(_flatten_messages(value, f"{prefix}.{key}" if prefix else str(key)))
    elif isinstance(messages, list):
        if all(isinstance(m, str) for m in messages):
            out.append({"field": prefix or None, "issue": "; ".join(messages)})
        else:
            for item in messages:
                out.extend(_flatten_messages(item, prefix))
    else:
        out.append({"field": prefix or None, "issue": str(messages)})
    return out


def register_error_handlers(app: Flask) -> None:
    """Install handlers. Call AFTER flask-smorest's Api.init_app so ours take precedence."""

    @app.errorhandler(AppError)
    def handle_app_error(err: AppError):
        resp = jsonify(error_body(err.code, err.message, err.details))
        resp.status_code = err.status
        for key, value in err.headers.items():
            resp.headers[key] = value
        return resp

    @app.errorhandler(HTTPException)
    def handle_http_exception(err: HTTPException):
        data = getattr(err, "data", None) or {}
        if err.code == 422 and "messages" in data:
            # webargs/flask-smorest schema validation -> our 400 contract
            resp = jsonify(
                error_body("VALIDATION_ERROR", "The request is invalid.", _flatten_messages(data["messages"]))
            )
            resp.status_code = 400
            return resp
        code_map = {
            400: "BAD_REQUEST",
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            409: "CONFLICT",
            413: "PAYLOAD_TOO_LARGE",
            415: "UNSUPPORTED_MEDIA_TYPE",
            429: "RATE_LIMITED",
        }
        resp = jsonify(error_body(code_map.get(err.code or 500, "HTTP_ERROR"), err.description or err.name))
        resp.status_code = err.code or 500
        return resp

    @app.errorhandler(Exception)
    def handle_unexpected(err: Exception):
        log.exception("unhandled exception", extra={"error_type": type(err).__name__})
        resp = jsonify(error_body("INTERNAL_ERROR", "An unexpected error occurred."))
        resp.status_code = 500
        return resp
