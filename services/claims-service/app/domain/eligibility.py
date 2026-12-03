"""Claim eligibility against a policy snapshot (FR-CLM-01/02). Pure functions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

ACTIVE = "ACTIVE"


@dataclass(frozen=True)
class PolicySnapshot:
    """The parts of policy-service's ``GET /internal/policies/{id}`` that eligibility needs."""

    id: str
    customer_id: str
    status: str
    start_date: date | None
    end_date: date | None
    sum_insured: int
    currency: str
    policy_number: str | None = None
    product_code: str | None = None
    product_line: str | None = None

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> PolicySnapshot:
        sum_insured = payload.get("sum_insured") or {}
        return cls(
            id=str(payload["id"]),
            customer_id=str(payload["customer_id"]),
            status=str(payload.get("status") or ""),
            start_date=_parse_date(payload.get("start_date")),
            end_date=_parse_date(payload.get("end_date")),
            sum_insured=int(sum_insured.get("amount") or 0),
            currency=str(sum_insured.get("currency") or "INR"),
            policy_number=payload.get("policy_number"),
            product_code=payload.get("product_code"),
            product_line=payload.get("product_line"),
        )


def _parse_date(value: Any) -> date | None:
    if not value:
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def is_owner(policy: PolicySnapshot, customer_id: str) -> bool:
    return policy.customer_id.lower() == str(customer_id).lower()


def remaining_sum_insured(sum_insured: int, already_approved: int) -> int:
    return max(sum_insured - already_approved, 0)


def eligibility_problems(
    policy: PolicySnapshot,
    *,
    incident_date: date,
    claimed_amount: int,
    claimed_currency: str,
    already_approved: int,
    today: date,
) -> list[dict[str, str]]:
    """Return every reason the claim is ineligible (empty list = eligible).

    Ownership is checked separately by the caller (a non-owner gets 404, not 422).
    """
    problems: list[dict[str, str]] = []
    if policy.status != ACTIVE:
        problems.append({"field": "policy_id", "issue": f"policy is {policy.status or 'UNKNOWN'}, not ACTIVE"})
    if incident_date > today:
        problems.append({"field": "incident_date", "issue": "is in the future"})
    if policy.start_date is None or policy.end_date is None:
        problems.append({"field": "incident_date", "issue": "policy has no coverage period"})
    elif not (policy.start_date <= incident_date <= policy.end_date):
        problems.append(
            {
                "field": "incident_date",
                "issue": f"outside coverage period {policy.start_date.isoformat()} to {policy.end_date.isoformat()}",
            }
        )
    if claimed_currency != policy.currency:
        problems.append({"field": "claimed_amount.currency", "issue": f"must be {policy.currency}"})
    if claimed_amount <= 0:
        problems.append({"field": "claimed_amount.amount", "issue": "must be > 0"})
    else:
        remaining = remaining_sum_insured(policy.sum_insured, already_approved)
        if claimed_amount > remaining:
            problems.append({"field": "claimed_amount.amount", "issue": f"exceeds remaining sum insured {remaining}"})
    return problems


def format_claim_number(year: int, sequence: int) -> str:
    """FR-CLM-09: ``CLM-{YYYY}-{6 digits}``."""
    return f"CLM-{year:04d}-{sequence % 1_000_000:06d}"
