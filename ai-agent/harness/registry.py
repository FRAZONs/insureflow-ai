"""Tool registry: the closed catalogue of tools (FR-AI-03) with role filtering."""

from __future__ import annotations

from typing import Any

from .types import ToolSpec


class Registry:
    def __init__(self, specs: list[ToolSpec]):
        self._specs = {s.name: s for s in specs}

    def get(self, name: Any) -> ToolSpec | None:
        return self._specs.get(name) if isinstance(name, str) else None

    def all(self) -> list[ToolSpec]:
        return list(self._specs.values())

    def for_role(self, role: str) -> list[ToolSpec]:
        return [s for s in self._specs.values() if role in s.roles]

    def schemas_for_role(self, role: str) -> list[dict[str, Any]]:
        return [{"name": s.name, "description": s.description, "parameters": s.schema} for s in self.for_role(role)]


def build_registry() -> Registry:
    from tools import ALL_TOOLS

    return Registry(list(ALL_TOOLS))
