"""Deterministic, structure-aware chunking (pure).

Markdown headings start a new section; each chunk remembers its heading path (for citations).
Paragraphs are packed up to ``max_chars``; oversized paragraphs are split on sentences, then on words.
Consecutive chunks of one section overlap by up to ``overlap`` characters (cut at a word boundary).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
MAX_CHUNKS_PER_DOCUMENT = 2000


@dataclass(frozen=True)
class Chunk:
    ordinal: int
    heading: str | None
    text: str


def _sections(body: str) -> list[tuple[str | None, str]]:
    path: list[tuple[int, str]] = []
    sections: list[tuple[str | None, list[str]]] = [(None, [])]
    for line in body.split("\n"):
        m = _HEADING.match(line)
        if m:
            level, title = len(m.group(1)), m.group(2).strip()
            path = [(lvl, t) for lvl, t in path if lvl < level] + [(level, title)]
            sections.append((" > ".join(t for _, t in path)[:300], []))
        else:
            sections[-1][1].append(line)
    return [(h, "\n".join(lines).strip()) for h, lines in sections if "\n".join(lines).strip()]


def _pieces(paragraph: str, max_chars: int) -> list[str]:
    if len(paragraph) <= max_chars:
        return [paragraph]
    out: list[str] = []
    for sentence in _SENTENCE.split(paragraph):
        if len(sentence) <= max_chars:
            out.append(sentence)
            continue
        words, cur = sentence.split(), ""
        for word in words:
            while len(word) > max_chars:  # pathological token (e.g. a long URL)
                if cur:
                    out.append(cur)
                    cur = ""
                out.append(word[:max_chars])
                word = word[max_chars:]
            if cur and len(cur) + 1 + len(word) > max_chars:
                out.append(cur)
                cur = word
            else:
                cur = f"{cur} {word}" if cur else word
        if cur:
            out.append(cur)
    return out


def _tail(text: str, overlap: int) -> str:
    if overlap <= 0 or len(text) <= overlap:
        return ""
    m = re.search(r"\s", text[-overlap:])
    return " ".join(text[-overlap:][m.end() :].split()) if m else ""


def chunk_text(body: str, *, max_chars: int = 1200, overlap: int = 150) -> list[Chunk]:
    if max_chars < 200:
        raise ValueError("max_chars must be at least 200")
    overlap = max(0, min(overlap, max_chars // 3))
    chunks: list[Chunk] = []
    for heading, text in _sections(body):
        paragraphs = [" ".join(p.split()) for p in re.split(r"\n\s*\n", text) if p.strip()]
        # (piece, starts_paragraph): pieces of one paragraph rejoin with a space, paragraphs with a blank line
        pieces = [(piece, i == 0) for p in paragraphs for i, piece in enumerate(_pieces(p, max_chars))]
        current = ""
        for piece, new_paragraph in pieces:
            sep = ("\n\n" if new_paragraph else " ") if current else ""
            if current and len(current) + len(sep) + len(piece) > max_chars:
                chunks.append(Chunk(len(chunks), heading, current))
                carry = _tail(current, overlap)
                current = f"{carry} {piece}" if carry and len(carry) + 1 + len(piece) <= max_chars else piece
            else:
                current = f"{current}{sep}{piece}"
        if current:
            chunks.append(Chunk(len(chunks), heading, current))
    if len(chunks) > MAX_CHUNKS_PER_DOCUMENT:
        raise ValueError(f"document produces more than {MAX_CHUNKS_PER_DOCUMENT} chunks; split it into smaller files")
    return chunks
