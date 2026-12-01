from __future__ import annotations

import itertools

import pytest

from app.domain import policy_state as ps

VALID = {
    (ps.PENDING_REVIEW, ps.PENDING_PAYMENT),
    (ps.PENDING_REVIEW, ps.REJECTED),
    (ps.PENDING_PAYMENT, ps.ACTIVE),
    (ps.PENDING_PAYMENT, ps.CANCELLED),
    (ps.ACTIVE, ps.CANCELLED),
    (ps.ACTIVE, ps.EXPIRED),
}
ALL_PAIRS = list(itertools.product(ps.STATUSES, ps.STATUSES))
INVALID = [pair for pair in ALL_PAIRS if pair not in VALID]


@pytest.mark.parametrize(("from_status", "to_status"), sorted(VALID))
def test_valid_transitions(from_status, to_status):
    """FR-POL-04: every allowed transition in ARCHITECTURE §6 is accepted."""
    assert ps.can_transition(from_status, to_status)
    ps.assert_transition(from_status, to_status)


@pytest.mark.parametrize(("from_status", "to_status"), INVALID)
def test_invalid_transitions(from_status, to_status):
    """FR-POL-04: every other (from, to) pair is rejected (mapped to 409 INVALID_TRANSITION)."""
    assert not ps.can_transition(from_status, to_status)
    with pytest.raises(ps.InvalidTransition) as exc:
        ps.assert_transition(from_status, to_status)
    assert exc.value.from_status == from_status and exc.value.to_status == to_status


def test_transition_table_covers_every_status():
    assert set(ps.TRANSITIONS) == set(ps.STATUSES)
    for status in ps.TERMINAL:
        assert ps.TRANSITIONS[status] == frozenset()


def test_unknown_status_cannot_transition():
    assert not ps.can_transition("DRAFT", ps.ACTIVE)


def test_initial_status_eligible_skips_review():
    """FR-POL-05: ELIGIBLE -> PENDING_PAYMENT."""
    assert ps.initial_status(ps.ELIGIBLE) == ps.PENDING_PAYMENT


def test_initial_status_refer_needs_review():
    """FR-POL-05: REFER -> PENDING_REVIEW."""
    assert ps.initial_status(ps.REFER) == ps.PENDING_REVIEW


@pytest.mark.parametrize("decision", [ps.DECLINE, "", "UNKNOWN"])
def test_initial_status_decline_raises(decision):
    with pytest.raises(ps.QuoteDeclined):
        ps.initial_status(decision)
