from __future__ import annotations

from datetime import date

from app.domain.eligibility import (
    PolicySnapshot,
    eligibility_problems,
    format_claim_number,
    is_owner,
    remaining_sum_insured,
)

TODAY = date(2026, 12, 1)
OWNER = "6f1c2c4e-1111-4222-8333-444455556666"


def policy(**overrides) -> PolicySnapshot:
    payload = {
        "id": "a6f0c1d2-0000-4000-8000-000000000001",
        "customer_id": OWNER,
        "status": "ACTIVE",
        "start_date": "2026-01-01",
        "end_date": "2026-12-31",
        "sum_insured": {"amount": 1_000_000, "currency": "INR"},
        "policy_number": "IF-HEALTH-2026-000001",
    }
    payload.update(overrides)
    return PolicySnapshot.from_payload(payload)


def check(p=None, *, incident=date(2026, 6, 1), amount=100_000, currency="INR", already=0):
    return eligibility_problems(
        p or policy(),
        incident_date=incident,
        claimed_amount=amount,
        claimed_currency=currency,
        already_approved=already,
        today=TODAY,
    )


def fields(problems):
    return {p["field"] for p in problems}


def test_eligible_claim_has_no_problems():
    """FR-CLM-01: ACTIVE, in period, within sum insured."""
    assert check() == []


def test_policy_must_be_active():
    """FR-CLM-01."""
    assert fields(check(policy(status="EXPIRED"))) == {"policy_id"}


def test_incident_must_be_in_coverage_period():
    """FR-CLM-01."""
    assert fields(check(incident=date(2025, 12, 31))) == {"incident_date"}
    assert check(incident=date(2026, 1, 1)) == []
    assert check(incident=date(2026, 12, 1)) == []


def test_incident_cannot_be_in_future():
    problems = check(policy(end_date="2027-12-31"), incident=date(2026, 12, 2))
    assert any(p["issue"] == "is in the future" for p in problems)


def test_policy_without_dates_is_ineligible():
    assert fields(check(policy(start_date=None, end_date=None))) == {"incident_date"}


def test_amount_must_not_exceed_remaining_sum_insured():
    """FR-CLM-02: claimed <= sum insured minus already-approved amounts."""
    assert check(amount=1_000_000) == []
    assert fields(check(amount=1_000_001)) == {"claimed_amount.amount"}
    assert fields(check(amount=600_000, already=500_000)) == {"claimed_amount.amount"}
    assert check(amount=500_000, already=500_000) == []


def test_amount_must_be_positive():
    """FR-CLM-02: amount > 0."""
    assert fields(check(amount=0)) == {"claimed_amount.amount"}


def test_currency_must_match():
    assert fields(check(currency="USD")) == {"claimed_amount.currency"}


def test_multiple_problems_are_all_reported():
    problems = check(policy(status="CANCELLED"), incident=date(2020, 1, 1), amount=10**9)
    assert fields(problems) == {"policy_id", "incident_date", "claimed_amount.amount"}


def test_owner_check_is_case_insensitive():
    assert is_owner(policy(), OWNER.upper())
    assert not is_owner(policy(), "00000000-0000-4000-8000-000000000000")


def test_remaining_sum_insured_never_negative():
    assert remaining_sum_insured(100, 30) == 70
    assert remaining_sum_insured(100, 300) == 0


def test_claim_number_format():
    """FR-CLM-09: CLM-{YYYY}-{6 digits}."""
    assert format_claim_number(2026, 42) == "CLM-2026-000042"
    assert format_claim_number(2026, 999_999) == "CLM-2026-999999"
