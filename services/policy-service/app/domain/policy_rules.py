"""Policy numbering, coverage dates and cancellation refunds (FR-POL-08/10)."""

from __future__ import annotations

from datetime import date, timedelta

LINES: tuple[str, ...] = ("LIFE", "HEALTH", "MOTOR", "TRAVEL")

FREE_LOOK_DAYS = 15
# Admin fee deducted from pro-rata refunds after the free-look period (paise). Simulated value.
CANCELLATION_ADMIN_FEE_PAISE = 50_000


def format_policy_number(line: str, year: int, sequence: int) -> str:
    """FR-POL-10: ``IF-{LINE}-{YYYY}-{6 digits}``."""
    if line not in LINES:
        raise ValueError(f"unknown product line {line!r}")
    if not 1 <= sequence <= 999_999:
        raise ValueError("policy number sequence must be between 1 and 999999")
    return f"IF-{line}-{year:04d}-{sequence:06d}"


def add_years(start: date, years: int) -> date:
    """Same calendar day ``years`` later; 29 Feb maps to 1 Mar in non-leap years."""
    try:
        return start.replace(year=start.year + years)
    except ValueError:
        return date(start.year + years, 3, 1)


def coverage_end(start: date, term_years: int) -> date:
    """end_date = start + term_years - 1 day (inclusive coverage)."""
    if term_years < 1:
        raise ValueError("term_years must be >= 1")
    return add_years(start, term_years) - timedelta(days=1)


def cancellation_refund(
    premium: int,
    start: date | None,
    end: date | None,
    cancel_on: date,
    *,
    free_look_days: int = FREE_LOOK_DAYS,
    admin_fee: int = CANCELLATION_ADMIN_FEE_PAISE,
) -> int:
    """FR-POL-08 refund in paise for an ACTIVE policy cancelled on ``cancel_on``.

    Full refund within the free-look period; afterwards pro-rata on unused days minus the admin fee.
    """
    if start is None or end is None:
        return premium
    if cancel_on < start + timedelta(days=free_look_days):
        return premium
    total_days = (end - start).days + 1
    unused_days = max((end - cancel_on).days, 0)
    pro_rata = premium * unused_days // total_days
    return max(pro_rata - admin_fee, 0)
