"""Output guard: grounding check, disclaimer injection, no leaking of ids (FR-AI-06, ARCHITECTURE §8)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

DISCLAIMER = (
    "Demo pricing, not an actuarial quotation. Premiums are indicative, non-binding and for demonstration only."
)
REMOVED_FIGURE = "[an amount here could not be verified against your data and was removed]"
GROUNDING_NOTE = "Note: some figures in my draft could not be verified against your data, so they were removed."
REMOVED_ID = "[id removed]"
CITATION_NOTE = "Note: a citation in my draft did not match any retrieved document, so it was removed."
UNCITED_NOTE = (
    "Note: this answer does not cite the documents that were retrieved; please check the sources below before "
    "relying on it."
)

_NUM = r"\d[\d,]*(?:\.\d+)?"
_UNIT = r"(lakhs?|lacs?|crores?|cr|k|l)"  # "l" as in "₹10L" (lakh)
_CURRENCY_RE = re.compile(
    rf"(?:₹|\b(?:Rs\.?|INR))\s*({_NUM})(?:\s*{_UNIT}\b)?|({_NUM})(?:\s*{_UNIT})?\s*(?:rupees|INR)\b",
    re.IGNORECASE,
)
_CUR = r"(?:₹|\b(?:Rs\.?|INR))"
# "₹10-50 lakh" (also en/em dash), "₹10 to 50 lakh", "₹10 lakh - ₹1 crore": a unit written once applies to both ends.
_RANGE_RE = re.compile(
    rf"{_CUR}\s*({_NUM})(?:\s*{_UNIT}\b)?\s*(?:-|\u2013|\u2014|to)\s*(?:{_CUR}\s*)?({_NUM})\s*{_UNIT}\b",
    re.IGNORECASE,
)
# Bare amounts the user typed without a currency marker ("10 lakh cover", "50k").
_BARE_RE = re.compile(rf"({_NUM})(?:\s*{_UNIT}\b)?", re.IGNORECASE)
_NUMBER_RE = re.compile(_NUM)
_UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_CITATION_RE = re.compile(r"\[(KB-[0-9a-fA-F]{8})\]")
_SPLIT_RE = re.compile(r"((?<=[.!?])\s+|\n+)")
_MULT = {"lakh": 10**5, "lac": 10**5, "l": 10**5, "crore": 10**7, "cr": 10**7, "k": 10**3}


def _to_decimal(raw: str) -> Decimal | None:
    try:
        return Decimal(raw.replace(",", ""))
    except Exception:  # noqa: BLE001
        return None


def _mult(unit: str | None) -> int:
    if not unit:
        return 1
    return _MULT.get(unit.lower().rstrip("s"), 1)


def _scaled(raw: str, unit: str | None) -> Decimal | None:
    value = _to_decimal(raw)
    return None if value is None else (value * _mult(unit)).quantize(Decimal("0.01"))


def figures_in_text(text: str) -> list[Decimal]:
    out = []
    for m in _RANGE_RE.finditer(text):
        low_unit = m.group(2) or m.group(4)
        for fig in (_scaled(m.group(1), low_unit), _scaled(m.group(3), m.group(4))):
            if fig is not None:
                out.append(fig)
    # Mask ranges so their ends are not re-read without the shared unit.
    text = _RANGE_RE.sub(lambda m: " " * len(m.group(0)), text)
    for m in _CURRENCY_RE.finditer(text):
        raw, unit = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        value = _to_decimal(raw)
        if value is not None:
            out.append((value * _mult(unit)).quantize(Decimal("0.01")))
    return out


def collect_numbers(obj: Any, into: set[Decimal] | None = None) -> set[Decimal]:
    """Every number in a structure; Money objects contribute their rupee value (paise / 100)."""
    into = into if into is not None else set()
    if isinstance(obj, bool) or obj is None:
        return into
    if isinstance(obj, int | float):
        into.add(Decimal(str(obj)).quantize(Decimal("0.01")))
    elif isinstance(obj, str):
        for m in _NUMBER_RE.finditer(obj):
            value = _to_decimal(m.group(0))
            if value is not None:
                into.add(value.quantize(Decimal("0.01")))
        # Currency figures written with a unit in tool text ("₹50 lakh" in a knowledge excerpt) count at
        # their scaled value, the same way the model's answer is read.
        into.update(figures_in_text(obj))
    elif isinstance(obj, dict):
        if (
            "amount" in obj
            and "currency" in obj
            and isinstance(obj["amount"], int)
            and not isinstance(obj["amount"], bool)
        ):
            into.add((Decimal(obj["amount"]) / 100).quantize(Decimal("0.01")))
            rest = {k: v for k, v in obj.items() if k not in {"amount", "currency"}}
            collect_numbers(rest, into)
        else:
            for value in obj.values():
                collect_numbers(value, into)
    elif isinstance(obj, list | tuple):
        for value in obj:
            collect_numbers(value, into)
    return into


def collect_strings(obj: Any, into: set[str] | None = None) -> set[str]:
    into = into if into is not None else set()
    if isinstance(obj, str):
        into.add(obj.lower())
    elif isinstance(obj, dict):
        for value in obj.values():
            collect_strings(value, into)
    elif isinstance(obj, list | tuple):
        for value in obj:
            collect_strings(value, into)
    return into


def user_figures(text: str) -> set[Decimal]:
    """Amounts the user typed this turn, with or without a currency marker; the model may echo them."""
    allowed = set(figures_in_text(text))
    for m in _BARE_RE.finditer(text):
        for fig in (_scaled(m.group(1), m.group(2)), _scaled(m.group(1), None)):
            if fig is not None:
                allowed.add(fig)
    return allowed


@dataclass
class GuardResult:
    text: str
    modified: bool
    disclaimer: str | None


def ground_text(text: str, allowed: set[Decimal]) -> tuple[str, bool]:
    """Replace every sentence containing a currency figure that is not in ``allowed``."""
    parts = _SPLIT_RE.split(text)
    modified = False
    for i in range(0, len(parts), 2):
        figs = figures_in_text(parts[i])
        if any(f not in allowed for f in figs):
            parts[i] = REMOVED_FIGURE
            modified = True
    return "".join(parts), modified


def strip_foreign_ids(text: str, allowed_strings: set[str]) -> tuple[str, bool]:
    changed = False

    def _sub(m: re.Match) -> str:
        nonlocal changed
        if m.group(0).lower() in allowed_strings:
            return m.group(0)
        changed = True
        return REMOVED_ID

    return _UUID_RE.sub(_sub, text), changed


def check_citations(text: str, allowed_strings: set[str]) -> tuple[str, set[str], bool]:
    """Remove ``[KB-xxxxxxxx]`` markers that match no retrieved passage. Returns (text, valid cited ids, changed)."""
    cited: set[str] = set()
    changed = False

    def _sub(m: re.Match) -> str:
        nonlocal changed
        if m.group(1).lower() in allowed_strings:
            cited.add("KB-" + m.group(1)[3:].lower())
            return "[KB-" + m.group(1)[3:].lower() + "]"
        changed = True
        return ""

    text = _CITATION_RE.sub(_sub, text)
    if changed:
        text = re.sub(r"[ \t]+([.,;:!?])", r"\1", re.sub(r"[ \t]{2,}", " ", text))
    return text, cited, changed


def sources_footer(cards: list[dict[str, Any]], cited: set[str]) -> tuple[str, bool]:
    """Harness-built source list for this turn's knowledge results (cited ones, or all if none were cited)."""
    items = [i for c in cards if c.get("type") == "sources" for i in c.get("items") or []]
    if not items:
        return "", False
    seen: dict[str, dict[str, Any]] = {}
    for item in items:
        seen.setdefault(item["citation"], item)
    chosen = [seen[c] for c in seen if c in cited] or list(seen.values())
    lines = []
    for i in chosen:
        section = f", section: {i['section']}" if i.get("section") else ""
        lines.append(
            f"[{i['citation']}] {i['document']}{section} (version {i['version']}, effective {i['effective_from']})"
        )
    uncited = not (cited & set(seen))
    return ("Retrieved sources:\n" if uncited else "Sources:\n") + "\n".join(lines), uncited


def finalize(
    text: str,
    cards: list[dict[str, Any]],
    grounding_sources: list[Any],
    *,
    user_text: str = "",
    user_sub: str = "",
) -> GuardResult:
    """Apply the output guard to the model's final text.

    ``grounding_sources``: tool results of the current turn (plus cards harness-built earlier in the conversation).
    Figures the user themself typed in this message may also be echoed.
    """
    allowed: set[Decimal] = set()
    for source in grounding_sources:
        collect_numbers(source, allowed)
    allowed |= user_figures(user_text)
    text, modified = ground_text(text, allowed)
    strings = collect_strings(grounding_sources)
    strings.add(user_sub.lower())
    strings |= {u.lower() for u in _UUID_RE.findall(user_text)}
    text, id_changed = strip_foreign_ids(text, strings)
    text, cited, citation_changed = check_citations(text, strings)
    if modified:
        text = f"{text}\n\n{GROUNDING_NOTE}"
    if citation_changed:
        text = f"{text}\n\n{CITATION_NOTE}"
    footer, uncited = sources_footer(cards, cited)
    if footer:
        text = f"{text}\n\n{UNCITED_NOTE}\n\n{footer}" if uncited else f"{text}\n\n{footer}"
    disclaimer = DISCLAIMER if any(c.get("type") in {"quote", "comparison"} for c in cards) else None
    return GuardResult(text.strip(), modified or id_changed or citation_changed, disclaimer)
