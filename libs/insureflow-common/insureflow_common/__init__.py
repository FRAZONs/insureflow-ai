"""Shared building blocks for InsureFlow AI services (see ARCHITECTURE.md ADR-10).

Services depend on a pinned version of this package; changes here are cross-cutting
and follow the change-control rules in skill.md §15.
"""

__version__ = "0.4.0"

ROLE_CLIENT = "CLIENT"
ROLE_AGENT = "AGENT"
ROLE_ADMIN = "ADMIN"
ROLE_SERVICE = "SERVICE"
HUMAN_ROLES = (ROLE_CLIENT, ROLE_AGENT, ROLE_ADMIN)
