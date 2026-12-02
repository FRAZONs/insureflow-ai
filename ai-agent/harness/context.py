"""Context manager: system prompt, user summary, last N turns within a token-ish budget."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from prompts import system_prompt
from sqlalchemy import select

from app.extensions import db
from app.models import Message

LIFETIME_FACTOR = 20  # a conversation may use up to 20x the context budget in total (FR-AI-12)


def estimate_tokens(text: str) -> int:
    return len(text) // 4 + 1


def card_note(cards: list[dict[str, Any]]) -> str:
    """Compact, harness-built facts about cards shown earlier, so the model can refer to ids (e.g. a quote)."""
    notes = []
    for c in cards:
        kind = c.get("type")
        if kind == "quote":
            q = c["quote"]
            notes.append(
                f"quote id={q.get('id')} product={q.get('product_code')} sum_insured_paise="
                f"{(q.get('sum_insured') or {}).get('amount')} premium_paise={(q.get('premium') or {}).get('amount')} "
                f"decision={q.get('decision')}"
            )
        elif kind == "policies":
            notes.append(
                "policies: "
                + ", ".join(
                    f"{p.get('policy_number') or 'application'} id={p.get('id')} {p.get('status')}"
                    for p in c["items"][:10]
                )
            )
        elif kind == "products":
            notes.append("products: " + ", ".join(f"{p.get('code')}" for p in c["items"][:10]))
        elif kind == "sources":
            notes.append(
                "knowledge sources: "
                + ", ".join(f"{s.get('citation')}={s.get('document')} v{s.get('version')}" for s in c["items"][:8])
            )
        elif kind == "action_result":
            notes.append(f"action_result: {c.get('summary')}")
    return ("\n[cards shown: " + "; ".join(notes) + "]") if notes else ""


def build_system(role: str) -> str:
    return f"{system_prompt()}\nThe signed-in user's role is {role}. Today is {datetime.now(UTC).date().isoformat()}."


def build_history(
    conversation_id: uuid.UUID, budget_tokens: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Return ``(messages, cards, total_tokens)``: the newest messages within budget, oldest first.

    The current user message must already be stored; it is excluded here (the loop appends it).
    ``cards`` are all harness-built cards in those messages (used to ground follow-up answers).
    ``total_tokens`` estimates the whole stored conversation (for the per-conversation cap).
    """
    rows = list(
        db.session.execute(
            select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at.desc())
        ).scalars()
    )
    rows = rows[1:] if rows and rows[0].role == "user" else rows  # drop the just-stored user message
    total = sum(estimate_tokens(r.content) for r in rows)
    picked: list[Message] = []
    used = 0
    for r in rows:
        cost = estimate_tokens(r.content) + (50 if r.cards else 0)
        if picked and used + cost > budget_tokens:
            break
        picked.append(r)
        used += cost
    picked.reverse()
    while picked and picked[0].role != "user":
        picked.pop(0)
    messages: list[dict[str, Any]] = []
    cards: list[dict[str, Any]] = []
    for r in picked:
        entry: dict[str, Any] = {"role": r.role, "content": r.content, "cards": r.cards or []}
        if r.role == "assistant" and r.cards:
            entry["content"] = r.content + card_note(r.cards)
            cards.extend(r.cards)
        messages.append(entry)
    return messages, cards, total
