from __future__ import annotations

from datetime import date

import pytest

from app.domain import policy_rules as pr


@pytest.mark.parametrize(
    ("line", "year", "seq", "expected"),
    [
        ("HEALTH", 2026, 123, "IF-HEALTH-2026-000123"),
        ("LIFE", 2027, 1, "IF-LIFE-2027-000001"),
        ("MOTOR", 2026, 999_999, "IF-MOTOR-2026-999999"),
        ("TRAVEL", 2030, 42, "IF-TRAVEL-2030-000042"),
    ],
)
def test_policy_number_format(line, year, seq, expected):
    """FR-POL-10: IF-{LINE}-{YYYY}-{6 digits}."""
    assert pr.format_policy_number(line, year, seq) == expected


@pytest.mark.parametrize(("line", "seq"), [("PET", 1), ("HEALTH", 0), ("HEALTH", 1_000_000)])
def test_policy_number_rejects_bad_input(line, seq):
    with pytest.raises(ValueError):
        pr.format_policy_number(line, 2026, seq)


@pytest.mark.parametrize(
    ("start", "term", "end"),
    [
        (date(2026, 12, 1), 1, date(2027, 11, 30)),
        (date(2026, 1, 1), 1, date(2026, 12, 31)),
        (date(2026, 3, 1), 3, date(2029, 2, 28)),
        (date(2028, 2, 29), 1, date(2029, 2, 28)),  # leap-day start
        (date(2028, 2, 29), 4, date(2032, 2, 28)),
        (date(2026, 6, 15), 20, date(2046, 6, 14)),
    ],
)
def test_coverage_end(start, term, end):
    """end_date = start + term_years - 1 day."""
    assert pr.coverage_end(start, term) == end


def test_coverage_end_rejects_zero_term():
    with pytest.raises(ValueError):
        pr.coverage_end(date(2026, 1, 1), 0)


def test_refund_full_within_free_look():
    """FR-POL-08: full refund inside the 15-day free-look period."""
    start, end = date(2026, 1, 1), date(2026, 12, 31)
    assert pr.cancellation_refund(365_000, start, end, date(2026, 1, 15)) == 365_000


def test_refund_pro_rata_after_free_look_minus_fee():
    """FR-POL-08: pro-rata on unused days minus the admin fee."""
    start, end = date(2026, 1, 1), date(2026, 12, 31)
    # 365 days total; cancelled on 2 Jul -> 182 unused days.
    refund = pr.cancellation_refund(3_650_000, start, end, date(2026, 7, 2), admin_fee=10_000)
    assert refund == 3_650_000 * 182 // 365 - 10_000


def test_refund_never_negative():
    start, end = date(2026, 1, 1), date(2026, 12, 31)
    assert pr.cancellation_refund(10_000, start, end, date(2026, 12, 30)) == 0


def test_refund_without_dates_is_full():
    assert pr.cancellation_refund(5_000, None, None, date(2026, 1, 1)) == 5_000
