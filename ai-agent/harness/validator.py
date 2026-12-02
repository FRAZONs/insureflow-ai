"""Argument validation against each tool's JSON schema, with a bounded repair loop (FR-AI-07)."""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator

MAX_REPAIRS = 2


def validate_args(schema: dict[str, Any], args: Any) -> list[dict[str, str]]:
    """Return a list of ``{field, issue}`` errors (empty when valid)."""
    if not isinstance(args, dict):
        return [{"field": "", "issue": "arguments must be a JSON object"}]
    errors = []
    for err in sorted(Draft202012Validator(schema).iter_errors(args), key=lambda e: list(e.absolute_path)):
        errors.append({"field": ".".join(str(p) for p in err.absolute_path), "issue": err.message[:200]})
    return errors


class RepairTracker:
    """Counts invalid attempts per tool within one user turn; at most MAX_REPAIRS repairs are allowed."""

    def __init__(self, max_repairs: int = MAX_REPAIRS):
        self.max_repairs = max_repairs
        self._invalid: dict[str, int] = {}

    def record_invalid(self, tool: str) -> bool:
        """Record a failure. Returns True when the model may try again, False when repairs are exhausted."""
        self._invalid[tool] = self._invalid.get(tool, 0) + 1
        return self._invalid[tool] <= self.max_repairs
