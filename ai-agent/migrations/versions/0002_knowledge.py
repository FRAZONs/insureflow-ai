"""knowledge base for retrieval (RAG): knowledge_documents, knowledge_chunks

Uses only built-in PostgreSQL 16 features (generated tsvector column + GIN index). No extension
(pgvector) is required: the compose image postgres:16-alpine does not ship it. Embeddings, when
configured, are stored as float32 bytes and scored in the application (see ai-agent/README.md).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

_TS = sa.DateTime(timezone=True)
# Must match app.models.KNOWLEDGE_TSV_EXPR.
_TSV = "to_tsvector('english'::regconfig, coalesce(heading, '') || ' ' || text)"


def upgrade():
    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("doc_key", sa.String(80), nullable=False),
        sa.Column("version", sa.String(32), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("doc_type", sa.String(32), nullable=False),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("product_code", sa.String(64)),
        sa.Column("access_scope", sa.String(16), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date()),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
        sa.Column("source", sa.String(300), nullable=False),
        sa.Column("approved_by", sa.String(120), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("withdrawn_at", _TS),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("doc_key", "version", name="uq_knowledge_documents_key_version"),
        sa.CheckConstraint(
            "doc_type IN ('BROCHURE','POLICY_WORDING','FAQ','UNDERWRITING_GUIDE')", name="ck_knowledge_documents_type"
        ),
        sa.CheckConstraint(
            "category IN ('LIFE','HEALTH','MOTOR','TRAVEL','GENERAL')", name="ck_knowledge_documents_category"
        ),
        # Only scopes the retriever knows how to filter can be stored; restricted material is never indexed.
        sa.CheckConstraint("access_scope IN ('PUBLIC','STAFF')", name="ck_knowledge_documents_scope"),
        sa.CheckConstraint("status IN ('ACTIVE','WITHDRAWN')", name="ck_knowledge_documents_status"),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from", name="ck_knowledge_documents_dates"
        ),
    )
    op.create_index("ix_knowledge_documents_doc_key", "knowledge_documents", ["doc_key"])
    op.create_table(
        "knowledge_chunks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "document_id", sa.Uuid(), sa.ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("heading", sa.String(300)),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", sa.LargeBinary()),
        sa.Column("embedding_model", sa.String(120)),
        sa.Column("tsv", postgresql.TSVECTOR(), sa.Computed(_TSV, persisted=True)),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("document_id", "ordinal", name="uq_knowledge_chunks_doc_ordinal"),
    )
    op.create_index("ix_knowledge_chunks_document_id", "knowledge_chunks", ["document_id"])
    op.create_index("ix_knowledge_chunks_tsv", "knowledge_chunks", ["tsv"], postgresql_using="gin")


def downgrade():
    op.drop_table("knowledge_chunks")
    op.drop_table("knowledge_documents")
