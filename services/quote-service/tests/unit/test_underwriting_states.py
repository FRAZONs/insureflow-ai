from __future__ import annotations

from datetime import date

import pytest

from app.domain import states
from app.domain.underwriting import (
    AUTO_APPROVE_LIMIT_PAISE,
    DECLINE,
    ELIGIBLE,
    REFER,
    ProductBounds,
    age_on,
    decide,
)

BOUNDS = ProductBounds(
    min_sum_insured_paise=10_000_000,  # INR 1 lakh
    max_sum_insured_paise=1_000_000_000,  # INR 1 crore
    term_options_years=(1, 2, 3),
    min_entry_age=18,
    max_entry_age=65,
)


def _decide(age=30, si=50_000_000, term=1, smoker=False):
    return decide(BOUNDS, age=age, sum_insured_paise=si, term_years=term, smoker=smoker)


def test_eligible_within_bounds():
    """FR-QUO-04: within all bounds gives ELIGIBLE with no reasons."""
    result = _decide()
    assert result.decision == ELIGIBLE and result.reasons == []


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"age": 17}, "AGE_BELOW_MIN_ENTRY_AGE"),
        ({"age": 66}, "AGE_ABOVE_MAX_ENTRY_AGE"),
        ({"si": 9_999_999}, "SUM_INSURED_BELOW_MIN"),
        ({"si": 1_000_000_001}, "SUM_INSURED_ABOVE_MAX"),
        ({"term": 5}, "TERM_NOT_OFFERED"),
    ],
)
def test_decline_reasons(kwargs, reason):
    """FR-QUO-04: age/sum insured/term outside product bounds gives DECLINE."""
    result = _decide(**kwargs)
    assert result.decision == DECLINE and result.reasons == [reason]


def test_bounds_are_inclusive():
    """FR-QUO-04: boundary values are accepted."""
    assert _decide(age=18).decision == ELIGIBLE
    assert _decide(age=65).decision == ELIGIBLE
    assert _decide(si=10_000_000).decision == ELIGIBLE


def test_multiple_decline_reasons_and_decline_beats_refer():
    """FR-QUO-04: all decline reasons reported; refer triggers ignored once declined."""
    result = _decide(age=70, term=4, smoker=True)
    assert result.decision == DECLINE
    assert result.reasons == ["AGE_ABOVE_MAX_ENTRY_AGE", "TERM_NOT_OFFERED"]


def test_refer_above_auto_limit():
    """FR-QUO-04: sum insured above INR 50 lakh gives REFER."""
    assert _decide(si=AUTO_APPROVE_LIMIT_PAISE).decision == ELIGIBLE
    result = _decide(si=AUTO_APPROVE_LIMIT_PAISE + 100)
    assert result.decision == REFER and result.reasons == ["SUM_INSURED_ABOVE_AUTO_LIMIT"]


def test_refer_smoker_over_50():
    """FR-QUO-04: smoker older than 50 gives REFER."""
    assert _decide(age=50, smoker=True).decision == ELIGIBLE
    assert _decide(age=51, smoker=False).decision == ELIGIBLE
    result = _decide(age=51, smoker=True, si=AUTO_APPROVE_LIMIT_PAISE + 100)
    assert result.decision == REFER
    assert result.reasons == ["SUM_INSURED_ABOVE_AUTO_LIMIT", "SMOKER_OVER_50"]


@pytest.mark.parametrize(
    ("dob", "on", "age"),
    [
        (date(1990, 6, 15), date(2026, 6, 14), 35),
        (date(1990, 6, 15), date(2026, 6, 15), 36),
        (date(2000, 2, 29), date(2026, 2, 28), 25),
        (date(2000, 2, 29), date(2026, 3, 1), 26),
    ],
)
def test_age_on(dob, on, age):
    assert age_on(dob, on) == age


ALLOWED = {
    ("OPEN", "ACCEPTED"),
    ("OPEN", "WITHDRAWN"),
    ("OPEN", "EXPIRED"),
    ("ACCEPTED", "CONVERTED"),
    ("ACCEPTED", "EXPIRED"),
}


@pytest.mark.parametrize("current", states.STATUSES)
@pytest.mark.parametrize("target", states.STATUSES)
def test_every_transition_pair(current, target):
    """FR-QUO-05: explicit transition table; every (from, to) pair checked."""
    assert states.can_transition(current, target) is ((current, target) in ALLOWED)


def test_unknown_status_has_no_transitions():
    assert states.can_transition("BOGUS", "OPEN") is False
