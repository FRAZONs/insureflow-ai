"""AI claim review (FR-AI-13, ADR-22): claim_reviews (append-only) and claim_review_requests (work queue)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

_TS = sa.DateTime(timezone=True)


def upgrade():
    op.create_table(
        "claim_reviews",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("claim_id", sa.Uuid(), nullable=False),
        sa.Column("claim_number", sa.String(20)),
        sa.Column("claim_version", sa.Integer()),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("recommendation", sa.String(24)),
        sa.Column("confidence", sa.String(8)),
        sa.Column("summary", sa.Text()),
        sa.Column("suggested_amount", sa.BigInteger()),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("findings", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("rule_checks", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("extracted_figures", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("missing_documents", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("documents", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("sources", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("guard_notes", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("model", sa.String(120)),
        sa.Column("trigger", sa.String(32), nullable=False),
        sa.Column("error_code", sa.String(48)),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('COMPLETED','FAILED')", name="ck_claim_reviews_status"),
        sa.CheckConstraint(
            "recommendation IS NULL OR recommendation IN ('ACCEPT','REJECT','INSUFFICIENT_EVIDENCE')",
            name="ck_claim_reviews_recommendation",
        ),
    )
    op.create_index("ix_claim_reviews_claim_id_created_at", "claim_reviews", ["claim_id", "created_at"])
    # A review is evidence of what the AI advised at that time: never rewritten (forbid_mutation is from 0001).
    op.execute(
        "CREATE TRIGGER claim_reviews_append_only BEFORE UPDATE OR DELETE ON claim_reviews "
        "FOR EACH ROW EXECUTE FUNCTION forbid_mutation();"
    )
    op.create_table(
        "claim_review_requests",
        sa.Column("claim_id", sa.Uuid(), primary_key=True),
        sa.Column("trigger", sa.String(32), nullable=False),
        sa.Column("due_at", _TS, nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(48)),
        sa.Column("requested_by", sa.String(64)),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_claim_review_requests_due_at", "claim_review_requests", ["due_at"])


def downgrade():
    op.drop_index("ix_claim_review_requests_due_at", table_name="claim_review_requests")
    op.drop_table("claim_review_requests")
    op.execute("DROP TRIGGER IF EXISTS claim_reviews_append_only ON claim_reviews;")
    op.drop_index("ix_claim_reviews_claim_id_created_at", table_name="claim_reviews")
    op.drop_table("claim_reviews")
