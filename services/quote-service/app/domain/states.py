"""Quote status state machine (FR-QUO-05)."""

from __future__ import annotations

OPEN = "OPEN"
ACCEPTED = "ACCEPTED"
CONVERTED = "CONVERTED"
EXPIRED = "EXPIRED"
WITHDRAWN = "WITHDRAWN"
STATUSES = (OPEN, ACCEPTED, CONVERTED, EXPIRED, WITHDRAWN)

TRANSITIONS: dict[str, frozenset[str]] = {
    OPEN: frozenset({ACCEPTED, WITHDRAWN, EXPIRED}),
    ACCEPTED: frozenset({CONVERTED, EXPIRED}),
    CONVERTED: frozenset(),
    EXPIRED: frozenset(),
    WITHDRAWN: frozenset(),
}

# Statuses whose validity window still matters (they lapse to EXPIRED).
EXPIRABLE = frozenset({OPEN, ACCEPTED})


def can_transition(current: str, target: str) -> bool:
    return target in TRANSITIONS.get(current, frozenset())
