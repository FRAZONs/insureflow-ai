"""Permission gate: unknown tool or role-denied tools are DENIED, READ is auto, CONFIRM needs a user click."""

from __future__ import annotations

from dataclasses import dataclass

from .registry import Registry
from .types import CONFIRM, READ

ALLOW = "ALLOW"
NEEDS_CONFIRMATION = "CONFIRM"
DENY = "DENY"


@dataclass(frozen=True)
class Decision:
    verdict: str
    reason: str = ""


def check(registry: Registry, role: str, tool_name: str) -> Decision:
    spec = registry.get(tool_name)
    if spec is None:
        return Decision(DENY, "unknown_tool")
    if role not in spec.roles:
        return Decision(DENY, "role_not_permitted")
    if spec.tier == READ:
        return Decision(ALLOW)
    if spec.tier == CONFIRM:
        return Decision(NEEDS_CONFIRMATION)
    return Decision(DENY, "unknown_tier")
