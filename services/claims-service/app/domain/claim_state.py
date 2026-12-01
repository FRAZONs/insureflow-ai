"""Claim state machine (ARCHITECTURE.md §6, FR-CLM-03/05/07).

SUBMITTED -> UNDER_REVIEW            (admin)
UNDER_REVIEW -> APPROVED | REJECTED  (admin; APPROVED needs amount <= claimed, REJECTED needs a reason)
APPROVED -> SETTLED                  (system, on payout.succeeded)
REJECTED and SETTLED are terminal. No other transition is allowed.
"""

from __future__ import annotations

from . import InvalidDecision, InvalidTransition, RuleViolation

SUBMITTED = "SUBMITTED"
UNDER_REVIEW = "UNDER_REVIEW"
APPROVED = "APPROVED"
REJECTED = "REJECTED"
SETTLED = "SETTLED"

STATUSES = (SUBMITTED, UNDER_REVIEW, APPROVED, REJECTED, SETTLED)
TERMINAL = frozenset({REJECTED, SETTLED})
OPEN_STATUSES = frozenset({SUBMITTED, UNDER_REVIEW})
# Statuses whose approved amount consumes the policy's sum insured.
COMMITTED_STATUSES = frozenset({APPROVED, SETTLED})

ACTOR_ADMIN = "ADMIN"
ACTOR_SYSTEM = "SYSTEM"

# (from, to) -> which actor may perform it
TRANSITIONS: dict[tuple[str, str], str] = {
    (SUBMITTED, UNDER_REVIEW): ACTOR_ADMIN,
    (UNDER_REVIEW, APPROVED): ACTOR_ADMIN,
    (UNDER_REVIEW, REJECTED): ACTOR_ADMIN,
    (APPROVED, SETTLED): ACTOR_SYSTEM,
}

MAX_COMMENT_LENGTH = 1000


def can_transition(from_status: str, to_status: str, actor: str) -> bool:
    return TRANSITIONS.get((from_status, to_status)) == actor


def assert_transition(from_status: str, to_status: str, actor: str) -> None:
    """Raise ``InvalidTransition`` unless ``actor`` may move a claim from ``from_status`` to ``to_status``."""
    if to_status not in STATUSES:
        raise InvalidTransition("INVALID_TRANSITION", f"Unknown claim status {to_status}.")
    allowed_actor = TRANSITIONS.get((from_status, to_status))
    if allowed_actor is None:
        raise InvalidTransition(
            "INVALID_TRANSITION",
            f"A claim cannot move from {from_status} to {to_status}.",
            [{"field": "status", "issue": f"{from_status} -> {to_status} is not allowed"}],
        )
    if allowed_actor != actor:
        raise InvalidTransition(
            "INVALID_TRANSITION",
            f"{to_status} is set automatically when the payout is confirmed."
            if to_status == SETTLED
            else f"This transition is not available to {actor}.",
            [{"field": "status", "issue": f"{from_status} -> {to_status} requires {allowed_actor}"}],
        )


def validate_decision(
    to_status: str,
    *,
    comment: str | None,
    approved_amount: int | None,
    claimed_amount: int,
    remaining_sum_insured: int | None = None,
) -> None:
    """Field rules for an admin status change (FR-CLM-05). Call after ``assert_transition``."""
    if to_status == APPROVED:
        if approved_amount is None:
            raise InvalidDecision(
                "VALIDATION_ERROR",
                "An approved amount is required to approve a claim.",
                [{"field": "approved_amount", "issue": "required when status is APPROVED"}],
            )
        if approved_amount <= 0:
            raise InvalidDecision(
                "VALIDATION_ERROR",
                "The approved amount must be greater than zero.",
                [{"field": "approved_amount", "issue": "must be > 0"}],
            )
        if approved_amount > claimed_amount:
            raise RuleViolation(
                "APPROVED_AMOUNT_EXCEEDS_CLAIMED",
                "The approved amount cannot exceed the claimed amount.",
                [{"field": "approved_amount", "issue": f"must be <= claimed amount {claimed_amount}"}],
            )
        if remaining_sum_insured is not None and approved_amount > remaining_sum_insured:
            raise RuleViolation(
                "EXCEEDS_REMAINING_SUM_INSURED",
                "The approved amount exceeds the policy's remaining sum insured.",
                [{"field": "approved_amount", "issue": f"must be <= remaining sum insured {remaining_sum_insured}"}],
            )
    elif approved_amount is not None:
        raise InvalidDecision(
            "VALIDATION_ERROR",
            "An approved amount is only accepted when approving a claim.",
            [{"field": "approved_amount", "issue": "only allowed when status is APPROVED"}],
        )
    if to_status == REJECTED and not (comment or "").strip():
        raise InvalidDecision(
            "VALIDATION_ERROR",
            "A reason is required to reject a claim.",
            [{"field": "comment", "issue": "required when status is REJECTED"}],
        )
