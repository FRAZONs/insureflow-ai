"""Knowledge retrieval with access, status, effective-date and supersession filtering.

Two modes, always reported to the caller (never disguised):
* ``semantic``: an embedding provider is configured; cosine similarity over chunk vectors of the same model.
* ``lexical``: PostgreSQL full-text search (built in; no extension). Used when no embedder is configured
  (demo mode, Anthropic-only deployments), or as a labelled fallback when the embedder fails or the index
  has no vectors for the current model.

The filter SQL is static text with bound parameters only (skill.md §6); user input never becomes SQL.
"""

from __future__ import annotations

import heapq
import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import text

from app.extensions import db
from providers.base import ProviderError
from providers.embeddings import Embedder

from .documents import CATEGORIES, DOC_TYPES, scopes_for_role
from .ingest import embedding_input
from .vectors import dot, normalize, unpack

log = logging.getLogger(__name__)

SEMANTIC, LEXICAL = "semantic", "lexical"
MAX_TOP_K = 8
MAX_QUERY_LEXEMES = 16

# Shared filter: retrievable by this role, active, in force today, and not superseded by a newer version
# of the same document that is already in force.
_FILTER = """
    d.status = 'ACTIVE'
    AND d.access_scope = ANY(CAST(:scopes AS text[]))
    AND d.effective_from <= :today
    AND (d.effective_to IS NULL OR d.effective_to >= :today)
    AND NOT EXISTS (
        SELECT 1 FROM knowledge_documents n
        WHERE n.doc_key = d.doc_key AND n.status = 'ACTIVE'
          AND n.effective_from > d.effective_from AND n.effective_from <= :today
    )
    AND (CAST(:category AS text) IS NULL OR d.category = CAST(:category AS text))
    AND (CAST(:doc_type AS text) IS NULL OR d.doc_type = CAST(:doc_type AS text))
"""
_COLUMNS = """
    c.id, c.heading, c.text, d.title, d.doc_key, d.doc_type, d.category, d.product_code,
    d.version, d.effective_from, d.source
"""
# Reviewer note (skill.md §6): the f-strings below only splice the module constants _COLUMNS and _FILTER at
# import time; every runtime value (query, lexemes, role scopes, dates, filters) is a bound parameter.
_LEXEMES_SQL = text("SELECT array(SELECT unnest(tsvector_to_array(to_tsvector('english', :q))))")
_LEXICAL_SQL = text(
    f"""
    WITH q AS (SELECT CAST(:lexemes AS text[]) AS lx)
    SELECT {_COLUMNS},
           (SELECT count(*) FROM unnest(q.lx) AS l(lexeme)
             WHERE c.tsv @@ to_tsquery('simple', quote_literal(l.lexeme))) AS matched,
           ts_rank_cd(c.tsv, to_tsquery('simple', :orq)) AS rank
    FROM knowledge_chunks c JOIN knowledge_documents d ON d.id = c.document_id, q
    WHERE c.tsv @@ to_tsquery('simple', :orq) AND {_FILTER}
    ORDER BY matched DESC, rank DESC, d.effective_from DESC, c.id
    LIMIT :limit
    """  # noqa: S608 - constants only, see reviewer note
)
_SEMANTIC_SQL = text(
    f"""
    SELECT {_COLUMNS}, c.embedding
    FROM knowledge_chunks c JOIN knowledge_documents d ON d.id = c.document_id
    WHERE c.embedding IS NOT NULL AND c.embedding_model = :model AND {_FILTER}
    ORDER BY d.effective_from DESC, c.id
    LIMIT :limit
    """  # noqa: S608 - constants only, see reviewer note
)


@dataclass
class Passage:
    chunk_id: str
    citation: str
    text: str
    title: str
    section: str | None
    doc_key: str
    doc_type: str
    category: str
    product_code: str | None
    version: str
    effective_from: str
    source: str
    score: float


@dataclass
class RetrievalResult:
    mode: str
    passages: list[Passage] = field(default_factory=list)
    note: str | None = None  # why a fallback happened, etc.


def citation_for(chunk_id: Any) -> str:
    return "KB-" + str(chunk_id).replace("-", "")[:8].lower()


def _passage(row: Any, score: float) -> Passage:
    return Passage(
        chunk_id=str(row.id),
        citation=citation_for(row.id),
        text=row.text,
        title=row.title,
        section=row.heading,
        doc_key=row.doc_key,
        doc_type=row.doc_type,
        category=row.category,
        product_code=row.product_code,
        version=row.version,
        effective_from=row.effective_from.isoformat(),
        source=row.source,
        score=round(score, 4),
    )


def min_matched(n_lexemes: int) -> int:
    """A lexical hit must contain at least half of the query's content words (and at least one)."""
    return max(1, (n_lexemes + 1) // 2)


class Retriever:
    def __init__(
        self,
        embedder: Embedder | None,
        *,
        top_k: int = 4,
        min_similarity: float = 0.35,
        max_candidates: int = 5000,
    ):
        self.embedder = embedder
        self.top_k = max(1, min(top_k, MAX_TOP_K))
        self.min_similarity = min_similarity
        self.max_candidates = max_candidates

    @property
    def mode(self) -> str:
        return SEMANTIC if self.embedder else LEXICAL

    def search(
        self,
        query: str,
        role: str,
        *,
        category: str | None = None,
        doc_type: str | None = None,
        top_k: int | None = None,
        today: date | None = None,
    ) -> RetrievalResult:
        k = max(1, min(top_k or self.top_k, MAX_TOP_K))
        scopes = scopes_for_role(role)
        if not scopes or not query.strip():
            return RetrievalResult(self.mode)
        params = {
            "scopes": scopes,
            "today": today or datetime.now(UTC).date(),
            "category": category if category in CATEGORIES else None,
            "doc_type": doc_type if doc_type in DOC_TYPES else None,
        }
        if self.embedder is not None:
            try:
                result = self._semantic(query, k, params)
                if result is not None:
                    return result
                note = "no document vectors exist for the configured embedding model; re-run ingestion"
            except ProviderError as exc:
                log.warning("query embedding failed; falling back to lexical", extra={"error_type": str(exc)})
                note = "semantic search was unavailable"
            fallback = self._lexical(query, k, params)
            fallback.note = f"{note}; used keyword search instead"
            return fallback
        return self._lexical(query, k, params)

    def _semantic(self, query: str, k: int, params: dict[str, Any]) -> RetrievalResult | None:
        assert self.embedder is not None
        rows = db.session.execute(
            _SEMANTIC_SQL, {**params, "model": self.embedder.model, "limit": self.max_candidates + 1}
        ).all()
        if not rows:
            return None
        if len(rows) > self.max_candidates:
            log.warning("knowledge index exceeds RAG_MAX_CANDIDATES; scoring the newest candidates only")
            rows = rows[: self.max_candidates]
        qvec = normalize(self.embedder.embed([embedding_input("", None, query.strip())])[0])
        scored = ((dot(qvec, unpack(r.embedding)), i) for i, r in enumerate(rows))
        best = heapq.nlargest(k, (s for s in scored if s[0] >= self.min_similarity))
        return RetrievalResult(SEMANTIC, [_passage(rows[i], score) for score, i in best])

    def _lexical(self, query: str, k: int, params: dict[str, Any]) -> RetrievalResult:
        lexemes = list(db.session.execute(_LEXEMES_SQL, {"q": query[:500]}).scalar_one() or [])[:MAX_QUERY_LEXEMES]
        if not lexemes:
            return RetrievalResult(LEXICAL)
        orq = " | ".join("'" + lx.replace("'", "''") + "'" for lx in lexemes)
        rows = db.session.execute(_LEXICAL_SQL, {**params, "lexemes": lexemes, "orq": orq, "limit": k * 3}).all()
        need = min_matched(len(lexemes))
        hits = [r for r in rows if r.matched >= need][:k]
        return RetrievalResult(LEXICAL, [_passage(r, r.matched / len(lexemes)) for r in hits])
