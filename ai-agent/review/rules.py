"""Deterministic checks that run before (and override) the model. Pure functions, no I/O."""

from __future__ import annotations

from datetime import date
from typing import Any

PASS, FAIL, WARN, INFO = "PASS", "FAIL", "WARN", "INFO"


def _check(check_id: str, label: str, status: str, detail: str, *, blocking: bool = False) -> dict[str, Any]:
    return {"id": check_id, "label": label, "status": status, "detail": detail, "blocking": blocking}


def waiting_period_check(bundle: dict[str, Any], waiting: dict[str, Any] | None) -> dict[str, Any] | None:
    """Day of the policy on which the incident happened, against the wording's illness waiting period.

    Inside the window this is only a WARN here: whether it blocks depends on the cause (illness or accident), which
    only the documents show. ``engine.review`` settles it after reading the model's ``cause``.
    """
    policy = bundle.get("policy") or {}
    if not waiting or not policy.get("start_date"):
        return None
    try:
        day = (date.fromisoformat(bundle["claim"]["incident_date"]) - date.fromisoformat(policy["start_date"])).days
    except (KeyError, TypeError, ValueError):
        return None
    days = int(waiting["days"])
    if 0 <= day < days:
        return _check(
            "WAITING_PERIOD",
            "Initial waiting period",
            WARN,
            f"Incident on day {day} of the policy, inside the {days}-day waiting period for illness "
            f"({waiting['source']}). Accidents are covered from day one.",
        )
    return _check(
        "WAITING_PERIOD",
        "Initial waiting period",
        PASS,
        f"Incident on day {day} of the policy; the {days}-day illness waiting period has passed ({waiting['source']}).",
    )


def rule_checks(bundle: dict[str, Any], waiting: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Checks from claims-service's own eligibility result plus the document list.

    A blocking FAIL means the claim cannot be accepted whatever the documents say (no policy, incident outside the
    coverage period, more than the remaining sum insured). A policy that is not ACTIVE today is only a warning:
    the incident may predate a later lapse.
    """
    problems = bundle.get("eligibility_problems") or []
    policy = bundle.get("policy")
    checks: list[dict[str, Any]] = []

    def _issues(prefix: str) -> list[str]:
        return [str(p.get("issue")) for p in problems if str(p.get("field", "")).startswith(prefix)]

    if policy is None:
        checks.append(_check("POLICY_FOUND", "Policy exists", FAIL, "The policy was not found.", blocking=True))
    else:
        status = policy.get("status") or "UNKNOWN"
        checks.append(
            _check("POLICY_ACTIVE", "Policy active today", PASS if status == "ACTIVE" else WARN, f"Policy is {status}.")
        )
        date_issues = _issues("incident_date")
        checks.append(
            _check(
                "COVERAGE_PERIOD",
                "Incident within coverage period",
                FAIL if date_issues else PASS,
                "; ".join(date_issues) or f"Coverage {policy.get('start_date')} to {policy.get('end_date')}.",
                blocking=bool(date_issues),
            )
        )
        amount_issues = _issues("claimed_amount")
        checks.append(
            _check(
                "SUM_INSURED",
                "Claimed amount within remaining sum insured",
                FAIL if amount_issues else PASS,
                "; ".join(amount_issues) or "Within the remaining sum insured.",
                blocking=bool(amount_issues),
            )
        )

        if not date_issues:
            waiting_check = waiting_period_check(bundle, waiting)
            if waiting_check is not None:
                checks.append(waiting_check)

    documents = bundle.get("documents") or []
    checks.append(
        _check(
            "DOCUMENTS",
            "Supporting documents uploaded",
            PASS if documents else FAIL,
            f"{len(documents)} document(s)." if documents else "No documents have been uploaded yet.",
        )
    )
    history = bundle.get("previous_claims") or {}
    checks.append(
        _check(
            "CLAIM_HISTORY",
            "Previous claims (context only)",
            INFO,
            f"{int(history.get('count') or 0)} earlier claim(s) by this customer. "
            "History alone is never a reason to reject.",
        )
    )
    timeline = timeline_check(bundle.get("timeline"))
    if timeline is not None:
        checks.append(timeline)
    return checks


def timeline_check(timeline: dict[str, Any] | None) -> dict[str, Any] | None:
    """Where the claim sits in the policy: policy day of the incident, reporting delay, claims on this policy."""
    if not timeline:
        return None
    parts = []
    if timeline.get("policy_start"):
        parts.append(f"Policy started {timeline['policy_start']}")
    if timeline.get("policy_day_of_incident") is not None:
        parts.append(f"incident on policy day {timeline['policy_day_of_incident']}")
    if timeline.get("days_incident_to_submission") is not None:
        parts.append(f"reported {timeline['days_incident_to_submission']} day(s) after the incident")
    parts.append(f"{int(timeline.get('claims_on_policy') or 0)} earlier claim(s) on this policy")
    return _check("POLICY_TIMELINE", "Policy timeline (context only)", INFO, "; ".join(parts) + ".")


def blocking_failures(checks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [c for c in checks if c["status"] == FAIL and c["blocking"]]


def has_documents(checks: list[dict[str, Any]]) -> bool:
    return any(c["id"] == "DOCUMENTS" and c["status"] == PASS for c in checks)
