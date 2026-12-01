"""Pure claim rules: state machine, decision validation and eligibility (no Flask/DB imports)."""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    """Base class for rule failures. The service layer maps these to HTTP errors."""

    def __init__(self, code: str, message: str, details: list[dict[str, Any]] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or []


class InvalidTransition(DomainError):
    """Maps to 409 INVALID_TRANSITION."""


class InvalidDecision(DomainError):
    """A required decision field is missing or malformed. Maps to 400 VALIDATION_ERROR."""


class RuleViolation(DomainError):
    """Valid syntax, but a business rule is broken. Maps to 422."""
