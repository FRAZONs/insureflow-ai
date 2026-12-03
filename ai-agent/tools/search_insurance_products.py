"""search_insurance_products(line?, query?) -> GET /api/products (READ)."""

from __future__ import annotations

import re
from typing import Any

from harness.types import READ, ToolContext, ToolResult, ToolSpec
from providers.nlp import LINE_KEYWORDS, LINE_WORDS, closest, fuzzy_line

from .common import fail, items_of, paise_money

CARD_KEYS = ("code", "name", "line", "description")

# Words that say nothing about which product is wanted ("medical insurance plan" -> "medical").
STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "any",
        "all",
        "best",
        "cheap",
        "cheapest",
        "cover",
        "covers",
        "coverage",
        "for",
        "good",
        "i",
        "in",
        "insurance",
        "insurances",
        "me",
        "my",
        "need",
        "of",
        "on",
        "options",
        "plan",
        "plans",
        "policies",
        "policy",
        "product",
        "products",
        "scheme",
        "schemes",
        "show",
        "some",
        "suggest",
        "the",
        "to",
        "want",
        "what",
        "which",
        "with",
    ]
)
_WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)?")


def line_from_query(query: str) -> str | None:
    """The product line an everyday phrase names ("medical", "medicl", "mediclaim" -> HEALTH; "bike" -> MOTOR)."""
    lines = [line for line, pattern in LINE_WORDS.items() if re.search(pattern, query, re.IGNORECASE)]
    if len(lines) == 1:
        return lines[0]
    return None if lines else fuzzy_line(query)


def _terms(query: str, line: str | None) -> list[str]:
    """Search words left after dropping filler words and words that only name the line (typos included)."""
    out = []
    for w in _WORD.findall(query.lower()):
        if closest(w, STOPWORDS):
            continue
        keyword = closest(w, LINE_KEYWORDS)
        if keyword and LINE_KEYWORDS[keyword] == line:
            continue
        out.append(w)
    return out


def _matches(product: dict[str, Any], terms: list[str]) -> bool:
    text = f"{product.get('name', '')} {product.get('description', '')} {product.get('code', '')}".lower()
    words = set(_WORD.findall(text)) | set(text.replace("_", " ").split())
    return any(t in text or closest(t, words) for t in terms)


def build_card(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "type": "products",
        "items": [
            {
                **{k: p.get(k) for k in CARD_KEYS},
                "min_sum_insured": paise_money(p.get("min_sum_insured")),
                "max_sum_insured": paise_money(p.get("max_sum_insured")),
                "term_options_years": p.get("term_options_years") or [],
            }
            for p in items
        ],
    }


def run(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    query = (args.get("query") or "").strip()
    line = args.get("line") or line_from_query(query)
    params: dict[str, Any] = {"active": "true", "per_page": 50}
    if line:
        params["line"] = line
    res = ctx.executor.request("GET", "/api/products", ctx.token, params=params, request_id=ctx.request_id)
    if not res.ok:
        return fail(res)
    items = items_of(res.data)
    terms = _terms(query, line)
    note = None
    if terms:
        matched = [p for p in items if _matches(p, terms)]
        if matched:
            items = matched
        elif line:
            # Text that matches no product name in the line ("family", "senior") must not hide the whole line.
            note = f"No {line.lower()} product mentions {' or '.join(repr(t) for t in terms)}; all {line.lower()} products are listed."
        else:
            items = []
    card = build_card(items)
    data: dict[str, Any] = {
        "products": [
            {**c, "min_entry_age": p.get("min_entry_age"), "max_entry_age": p.get("max_entry_age")}
            for c, p in zip(card["items"], items, strict=True)
        ]
    }
    if line and not args.get("line"):
        data["line_from_query"] = line
    if note:
        data["note"] = note
    return ToolResult(ok=True, data=data, card=card, summary=f"{len(items)} product(s) found", status_code=res.status)


SPEC = ToolSpec(
    name="search_insurance_products",
    description=(
        "Search the active insurance products. Optionally filter by line (LIFE, HEALTH, MOTOR, TRAVEL) or text. "
        "Everyday words are understood: medical, mediclaim or hospital mean HEALTH; car, bike or scooter mean MOTOR; "
        "term plan means LIFE; trip or abroad mean TRAVEL."
    ),
    schema={
        "type": "object",
        "properties": {
            "line": {"enum": ["LIFE", "HEALTH", "MOTOR", "TRAVEL"]},
            "query": {"type": "string", "maxLength": 100},
        },
        "additionalProperties": False,
    },
    tier=READ,
    roles=("CLIENT", "AGENT", "ADMIN"),
    label="Searching products…",
    run=run,
)
