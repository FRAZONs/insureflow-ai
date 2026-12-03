"""Policy timeline and fraud signals for a claim (FR-CLM-10). Pure functions, no Flask/DB.

Signals are context for the claims administrator. None of them is a reason to reject on its own, none is sent to
the AI reviewer, and none changes a claim. Customer traits (age, gender, location, name) are never inputs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

INFO, WARN = "INFO", "WARN"
NOTE = "Signals are for the administrator's attention. None is a reason to reject on its own."

EARLY_CLAIM_DAYS = 30
LATE_REPORT_DAYS = 30
NEAR_LIMIT_SHARE = 0.95
FREQUENT_WINDOW_DAYS = 90
FREQUENT_COUNT = 3
REPEAT_WINDOW_DAYS = 365


@dataclass(frozen=True)
class OtherClaim:
    claim_number: str
    same_policy: bool
    claim_type: str
    claimed_amount: int
    incident_date: date
    submitted_on: date
    status: str


def signal(code: str, label: str, detail: str, severity: str = WARN) -> dict[str, str]:
    return {"code": code, "label": label, "detail": detail, "severity": severity}


def timeline(
    *,
    policy_start: date | None,
    policy_end: date | None,
    incident_date: date,
    submitted_on: date,
    others: list[OtherClaim],
    approved_on_policy: int,
) -> dict:
    """Dates that matter for this claim: where the incident falls in the policy, and earlier claims on it."""
    same_policy = [o for o in others if o.same_policy]
    return {
        "policy_start": policy_start.isoformat() if policy_start else None,
        "policy_end": policy_end.isoformat() if policy_end else None,
        "incident_date": incident_date.isoformat(),
        "policy_day_of_incident": (incident_date - policy_start).days if policy_start else None,
        "days_incident_to_submission": (submitted_on - incident_date).days,
        "claims_on_policy": len(same_policy),
        "approved_on_policy": approved_on_policy,
    }


def fraud_signals(
    *,
    claim_type: str,
    claimed_amount: int,
    remaining_sum_insured: int | None,
    policy_start: date | None,
    incident_date: date,
    submitted_on: date,
    others: list[OtherClaim],
    duplicate_documents: list[str],
    text_flags: list[str],
) -> list[dict[str, str]]:
    """Patterns an administrator should look at. Each says what was seen; none says the claim is false."""
    out: list[dict[str, str]] = []
    if policy_start is not None:
        day = (incident_date - policy_start).days
        if 0 <= day < EARLY_CLAIM_DAYS:
            out.append(
                signal(
                    "EARLY_CLAIM",
                    "Incident soon after the policy started",
                    f"The incident is on day {day} of the policy.",
                )
            )
    late = (submitted_on - incident_date).days
    if late > LATE_REPORT_DAYS:
        out.append(signal("LATE_REPORT", "Reported late", f"Submitted {late} days after the incident.", INFO))
    if (
        remaining_sum_insured
        and remaining_sum_insured > 0
        and claimed_amount >= NEAR_LIMIT_SHARE * remaining_sum_insured
    ):
        share = round(100 * claimed_amount / remaining_sum_insured)
        out.append(
            signal(
                "NEAR_LIMIT", "Amount at the remaining limit", f"The claim is {share}% of the remaining sum insured."
            )
        )
    recent = [o for o in others if 0 <= (submitted_on - o.submitted_on).days <= FREQUENT_WINDOW_DAYS]
    if len(recent) + 1 >= FREQUENT_COUNT:
        out.append(
            signal(
                "FREQUENT_CLAIMS",
                "Several claims in a short time",
                f"{len(recent) + 1} claims by this customer in {FREQUENT_WINDOW_DAYS} days.",
                INFO,
            )
        )
    repeats = [
        o.claim_number
        for o in others
        if o.claim_type == claim_type
        and o.claimed_amount == claimed_amount
        and abs((submitted_on - o.submitted_on).days) <= REPEAT_WINDOW_DAYS
    ]
    if repeats:
        out.append(
            signal(
                "REPEATED_AMOUNT",
                "Same type and amount as an earlier claim",
                f"Matches {', '.join(repeats[:3])}.",
            )
        )
    if duplicate_documents:
        out.append(
            signal(
                "DUPLICATE_DOCUMENT",
                "A document was already used on another claim",
                f"The same file is attached to {', '.join(duplicate_documents[:3])}.",
            )
        )
    if "INSTRUCTION_LIKE_TEXT" in text_flags:
        out.append(
            signal(
                "INSTRUCTION_LIKE_TEXT",
                "Description contains instructions",
                "The description contains text aimed at a reviewer or AI (for example 'approve this claim').",
            )
        )
    pii = [f.split(":", 1)[1] for f in text_flags if f.startswith("PERSONAL_DATA:")]
    if pii:
        out.append(
            signal(
                "PERSONAL_DATA_IN_TEXT",
                "Personal data in the description",
                f"The description contains {', '.join(k.lower() for k in pii)}; it is redacted before AI review.",
                INFO,
            )
        )
    return out
