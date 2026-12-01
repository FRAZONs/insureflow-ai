"""Underwriting decision, rule set v1 (FR-QUO-04). Pure: no Flask, DB or network."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

ELIGIBLE = "ELIGIBLE"
REFER = "REFER"
DECLINE = "DECLINE"
DECISIONS = (ELIGIBLE, REFER, DECLINE)

AUTO_APPROVE_LIMIT_PAISE = 5_000_000 * 100  # INR 50 lakh
SMOKER_REFER_AGE = 50  # smokers strictly older than this are referred

# Reason codes (stable, machine readable)
AGE_BELOW_MIN_ENTRY_AGE = "AGE_BELOW_MIN_ENTRY_AGE"
AGE_ABOVE_MAX_ENTRY_AGE = "AGE_ABOVE_MAX_ENTRY_AGE"
SUM_INSURED_BELOW_MIN = "SUM_INSURED_BELOW_MIN"
SUM_INSURED_ABOVE_MAX = "SUM_INSURED_ABOVE_MAX"
TERM_NOT_OFFERED = "TERM_NOT_OFFERED"
SUM_INSURED_ABOVE_AUTO_LIMIT = "SUM_INSURED_ABOVE_AUTO_LIMIT"
SMOKER_OVER_50 = "SMOKER_OVER_50"


@dataclass(frozen=True)
class ProductBounds:
    min_sum_insured_paise: int
    max_sum_insured_paise: int
    term_options_years: tuple[int, ...]
    min_entry_age: int
    max_entry_age: int


@dataclass(frozen=True)
class Decision:
    decision: str
    reasons: list[str]


def age_on(date_of_birth: date, on: date) -> int:
    """Completed years of age on ``on``."""
    years = on.year - date_of_birth.year
    if (on.month, on.day) < (date_of_birth.month, date_of_birth.day):
        years -= 1
    return years


def decide(bounds: ProductBounds, *, age: int, sum_insured_paise: int, term_years: int, smoker: bool) -> Decision:
    """DECLINE on hard product bounds; REFER on soft risk triggers; otherwise ELIGIBLE."""
    declines: list[str] = []
    if age < bounds.min_entry_age:
        declines.append(AGE_BELOW_MIN_ENTRY_AGE)
    if age > bounds.max_entry_age:
        declines.append(AGE_ABOVE_MAX_ENTRY_AGE)
    if sum_insured_paise < bounds.min_sum_insured_paise:
        declines.append(SUM_INSURED_BELOW_MIN)
    if sum_insured_paise > bounds.max_sum_insured_paise:
        declines.append(SUM_INSURED_ABOVE_MAX)
    if term_years not in bounds.term_options_years:
        declines.append(TERM_NOT_OFFERED)
    if declines:
        return Decision(DECLINE, declines)

    refers: list[str] = []
    if sum_insured_paise > AUTO_APPROVE_LIMIT_PAISE:
        refers.append(SUM_INSURED_ABOVE_AUTO_LIMIT)
    if smoker and age > SMOKER_REFER_AGE:
        refers.append(SMOKER_OVER_50)
    if refers:
        return Decision(REFER, refers)
    return Decision(ELIGIBLE, [])
