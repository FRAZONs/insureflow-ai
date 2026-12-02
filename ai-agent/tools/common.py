"""Helpers shared by the tool modules."""

from __future__ import annotations

from typing import Any

from harness.types import ExecResult, ToolResult, rupees_to_paise

DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"
UUID_PATTERN = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"

RISK_INPUTS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "description": "Optional underwriting inputs. Omit what you do not know; the service prefills from the profile.",
    "properties": {
        "date_of_birth": {"type": "string", "pattern": DATE_PATTERN, "description": "YYYY-MM-DD"},
        "smoker": {"type": "boolean"},
        "gender": {"enum": ["MALE", "FEMALE", "OTHER"]},
        "vehicle_age_years": {"type": "integer", "minimum": 0, "maximum": 50},
        "trip_days": {"type": "integer", "minimum": 1, "maximum": 365},
        "destination_region": {"enum": ["DOMESTIC", "ASIA", "EUROPE", "WORLDWIDE_EXCL_US", "WORLDWIDE"]},
    },
    "additionalProperties": False,
}

SUM_INSURED_SCHEMA: dict[str, Any] = {
    "type": "number",
    "exclusiveMinimum": 0,
    "description": "Sum insured in RUPEES (10 lakh = 1000000, 1 crore = 10000000).",
}


def fail(res: ExecResult) -> ToolResult:
    """Turn a failed gateway call into a structured, non-raising tool error."""
    return ToolResult(
        ok=False,
        status_code=res.status,
        error_code=res.error_code or "TOOL_ERROR",
        error_message=res.error_message or "The request failed.",
        details=res.details,
        summary=(res.error_message or "Request failed")[:120],
    )


def pick(obj: Any, keys: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(obj, dict):
        return {}
    return {k: obj[k] for k in keys if k in obj}


def items_of(data: Any) -> list[dict[str, Any]]:
    items = data.get("items") if isinstance(data, dict) else None
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def paise_money(value: Any) -> dict[str, Any] | None:
    return pick(value, ("amount", "currency")) or None if isinstance(value, dict) else None


def inr(paise: int) -> str:
    """Format paise as ₹ with Indian digit grouping (₹10,00,000 / ₹1,234.50)."""
    rupees, pp = divmod(int(paise), 100)
    s = str(rupees)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join([*groups, tail])
    return f"₹{s}" + (f".{pp:02d}" if pp else "")


def sum_insured_money(rupees: Any) -> dict[str, Any]:
    return {"amount": rupees_to_paise(rupees), "currency": "INR"}
