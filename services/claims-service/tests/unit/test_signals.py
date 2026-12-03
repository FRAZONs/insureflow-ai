"""FR-CLM-10: policy timeline and fraud signals (pure functions)."""

from __future__ import annotations

from datetime import date

from app.domain.signals import OtherClaim, fraud_signals, timeline

START = date(2026, 11, 1)


def other(number="CLM-2026-000001", *, same_policy=True, kind="HOSPITALIZATION", amount=100_000, on=date(2026, 11, 20)):
    return OtherClaim(number, same_policy, kind, amount, on, on, "SUBMITTED")


def codes(**kw):
    args = {
        "claim_type": "HOSPITALIZATION",
        "claimed_amount": 100_000,
        "remaining_sum_insured": 50_000_000,
        "policy_start": date(2026, 1, 1),
        "incident_date": date(2026, 11, 20),
        "submitted_on": date(2026, 11, 25),
        "others": [],
        "duplicate_documents": [],
        "text_flags": [],
    }
    args.update(kw)
    return [s["code"] for s in fraud_signals(**args)]


def test_timeline_counts_policy_days_and_claims_on_the_policy():
    t = timeline(
        policy_start=START,
        policy_end=date(2027, 10, 31),
        incident_date=date(2026, 11, 6),
        submitted_on=date(2026, 11, 8),
        others=[other(), other(same_policy=False)],
        approved_on_policy=250_000,
    )
    assert t["policy_day_of_incident"] == 5 and t["days_incident_to_submission"] == 2
    assert t["claims_on_policy"] == 1 and t["approved_on_policy"] == 250_000


def test_an_ordinary_claim_has_no_signals():
    assert codes() == []


def test_each_signal():
    assert codes(policy_start=date(2026, 11, 10)) == ["EARLY_CLAIM"]
    assert codes(submitted_on=date(2027, 1, 30)) == ["LATE_REPORT"]
    assert codes(remaining_sum_insured=100_000) == ["NEAR_LIMIT"]
    assert codes(others=[other("A", amount=1), other("B", amount=2)]) == ["FREQUENT_CLAIMS"]
    assert codes(others=[other("CLM-2026-000009", on=date(2026, 3, 1))]) == ["REPEATED_AMOUNT"]
    assert codes(duplicate_documents=["CLM-2026-000002"]) == ["DUPLICATE_DOCUMENT"]
    assert codes(text_flags=["INSTRUCTION_LIKE_TEXT", "PERSONAL_DATA:PHONE"]) == [
        "INSTRUCTION_LIKE_TEXT",
        "PERSONAL_DATA_IN_TEXT",
    ]


def test_signals_never_use_customer_traits():
    """FR-CLM-10 / bias: the function has no parameter for age, gender, location or name."""
    import inspect

    params = set(inspect.signature(fraud_signals).parameters)
    assert not params & {"age", "gender", "date_of_birth", "city", "state", "pincode", "name", "religion"}
