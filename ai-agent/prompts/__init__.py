"""Prompt assets: the system prompt and role-specific suggested prompts."""

from __future__ import annotations

from pathlib import Path

_DIR = Path(__file__).resolve().parent

SUGGESTED_PROMPTS: dict[str, list[str]] = {
    "CLIENT": [
        "I want health insurance for myself with coverage of 10 lakhs",
        "Show my policies",
        "Compare health plans",
        "What is the status of my claim?",
        "I want to file a claim",
    ],
    "AGENT": [
        "What insurance products do you offer?",
        "Compare health plans",
        "Show policies",
    ],
    "ADMIN": [
        "What insurance products are available?",
        "Compare health plans",
        "Show policies",
    ],
}


def system_prompt() -> str:
    return (_DIR / "system.md").read_text(encoding="utf-8")


def suggested_prompts(role: str) -> list[str]:
    return list(SUGGESTED_PROMPTS.get(role, SUGGESTED_PROMPTS["CLIENT"]))
