from __future__ import annotations

import itertools

import pytest

from app.domain import InvalidDecision, InvalidTransition, RuleViolation
from app.domain import claim_state as sm

VALID_ADMIN = {
    (sm.SUBMITTED, sm.UNDER_REVIEW),
    (sm.UNDER_REVIEW, sm.APPROVED),
    (sm.UNDER_REVIEW, sm.REJECTED),
}
VALID_SYSTEM = {(sm.APPROVED, sm.SETTLED)}
ALL_PAIRS = list(itertools.product(sm.STATUSES, sm.STATUSES))


@pytest.mark.parametrize(("from_status", "to_status"), sorted(VALID_ADMIN))
def test_valid_admin_transitions(from_status, to_status):
    """FR-CLM-03: allowed admin transitions pass."""
    sm.assert_transition(from_status, to_status, sm.ACTOR_ADMIN)
    assert sm.can_transition(from_status, to_status, sm.ACTOR_ADMIN)


def test_settlement_is_system_only():
    """FR-CLM-07: APPROVED -> SETTLED only by the payout event, never by an admin."""
    sm.assert_transition(sm.APPROVED, sm.SETTLED, sm.ACTOR_SYSTEM)
    with pytest.raises(InvalidTransition) as exc:
        sm.assert_transition(sm.APPROVED, sm.SETTLED, sm.ACTOR_ADMIN)
    assert exc.value.code == "INVALID_TRANSITION"


@pytest.mark.parametrize(("from_status", "to_status"), [p for p in ALL_PAIRS if p not in VALID_ADMIN])
def test_every_other_pair_is_invalid_for_admin(from_status, to_status):
    """FR-CLM-03: every other (from, to) pair, including self-loops, is rejected."""
    with pytest.raises(InvalidTransition) as exc:
        sm.assert_transition(from_status, to_status, sm.ACTOR_ADMIN)
    assert exc.value.code == "INVALID_TRANSITION"
    assert not sm.can_transition(from_status, to_status, sm.ACTOR_ADMIN)


@pytest.mark.parametrize(("from_status", "to_status"), [p for p in ALL_PAIRS if p not in VALID_SYSTEM])
def test_every_other_pair_is_invalid_for_system(from_status, to_status):
    """FR-CLM-03: the system actor may only settle."""
    with pytest.raises(InvalidTransition):
        sm.assert_transition(from_status, to_status, sm.ACTOR_SYSTEM)


def test_unknown_status_is_invalid():
    with pytest.raises(InvalidTransition):
        sm.assert_transition(sm.SUBMITTED, "PAID", sm.ACTOR_ADMIN)


def test_terminal_states_have_no_exits():
    """FR-CLM-03: REJECTED and SETTLED are terminal."""
    for terminal in sm.TERMINAL:
        assert not any(frm == terminal for frm, _ in sm.TRANSITIONS)


def test_approval_requires_amount():
    """FR-CLM-05: APPROVED needs an approved amount."""
    with pytest.raises(InvalidDecision) as exc:
        sm.validate_decision(sm.APPROVED, comment=None, approved_amount=None, claimed_amount=100)
    assert exc.value.details[0]["field"] == "approved_amount"


def test_approval_amount_must_be_positive():
    with pytest.raises(InvalidDecision):
        sm.validate_decision(sm.APPROVED, comment=None, approved_amount=0, claimed_amount=100)


def test_approval_amount_cannot_exceed_claimed():
    """FR-CLM-05: approved amount <= claimed amount."""
    with pytest.raises(RuleViolation) as exc:
        sm.validate_decision(sm.APPROVED, comment=None, approved_amount=101, claimed_amount=100)
    assert exc.value.code == "APPROVED_AMOUNT_EXCEEDS_CLAIMED"


def test_approval_amount_cannot_exceed_remaining_sum_insured():
    """FR-CLM-02: approvals never exceed the policy's remaining sum insured."""
    with pytest.raises(RuleViolation) as exc:
        sm.validate_decision(
            sm.APPROVED, comment=None, approved_amount=80, claimed_amount=100, remaining_sum_insured=50
        )
    assert exc.value.code == "EXCEEDS_REMAINING_SUM_INSURED"


def test_approval_with_valid_amount_passes():
    sm.validate_decision(sm.APPROVED, comment=None, approved_amount=100, claimed_amount=100, remaining_sum_insured=100)


def test_rejection_requires_reason():
    """FR-CLM-05: REJECTED needs a reason."""
    with pytest.raises(InvalidDecision) as exc:
        sm.validate_decision(sm.REJECTED, comment="  ", approved_amount=None, claimed_amount=100)
    assert exc.value.details[0]["field"] == "comment"
    sm.validate_decision(sm.REJECTED, comment="Pre-existing condition", approved_amount=None, claimed_amount=100)


def test_amount_only_allowed_on_approval():
    with pytest.raises(InvalidDecision):
        sm.validate_decision(sm.UNDER_REVIEW, comment=None, approved_amount=10, claimed_amount=100)
    sm.validate_decision(sm.UNDER_REVIEW, comment=None, approved_amount=None, claimed_amount=100)
