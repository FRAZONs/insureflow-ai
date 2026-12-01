"""Policy state machine (ARCHITECTURE.md §6, FR-POL-04/05).

The transition table is the single source of truth; the service layer calls
``assert_transition`` before every status change.
"""

from __future__ import annotations

PENDING_REVIEW = "PENDING_REVIEW"
PENDING_PAYMENT = "PENDING_PAYMENT"
ACTIVE = "ACTIVE"
EXPIRED = "EXPIRED"
CANCELLED = "CANCELLED"
REJECTED = "REJECTED"

STATUSES: tuple[str, ...] = (PENDING_REVIEW, PENDING_PAYMENT, ACTIVE, EXPIRED, CANCELLED, REJECTED)
TERMINAL: frozenset[str] = frozenset({EXPIRED, CANCELLED, REJECTED})

TRANSITIONS: dict[str, frozenset[str]] = {
    PENDING_REVIEW: frozenset({PENDING_PAYMENT, REJECTED}),
    PENDING_PAYMENT: frozenset({ACTIVE, CANCELLED}),
    ACTIVE: frozenset({CANCELLED, EXPIRED}),
    EXPIRED: frozenset(),
    CANCELLED: frozenset(),
    REJECTED: frozenset(),
}

# Underwriting decisions copied from the quote.
ELIGIBLE = "ELIGIBLE"
REFER = "REFER"
DECLINE = "DECLINE"
DECISIONS: tuple[str, ...] = (ELIGIBLE, REFER, DECLINE)


class InvalidTransition(Exception):
    def __init__(self, from_status: str, to_status: str):
        super().__init__(f"Cannot move a policy from {from_status} to {to_status}.")
        self.from_status = from_status
        self.to_status = to_status


class QuoteDeclined(Exception):
    pass


def can_transition(from_status: str, to_status: str) -> bool:
    return to_status in TRANSITIONS.get(from_status, frozenset())


def assert_transition(from_status: str, to_status: str) -> None:
    if not can_transition(from_status, to_status):
        raise InvalidTransition(from_status, to_status)


def initial_status(decision: str) -> str:
    """FR-POL-05: ELIGIBLE skips review, REFER needs an admin decision, DECLINE cannot be sold."""
    if decision == ELIGIBLE:
        return PENDING_PAYMENT
    if decision == REFER:
        return PENDING_REVIEW
    raise QuoteDeclined(decision)
