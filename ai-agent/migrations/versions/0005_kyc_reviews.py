"""AI KYC review (FR-AI-16, ADR-23): kyc_reviews (append-only) and kyc_review_requests (work queue)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

_TS = sa.DateTime(timezone=True)


def upgrade():
    op.create_table(
        "kyc_reviews",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("recommendation", sa.String(24)),
        sa.Column("confidence", sa.String(8)),
        sa.Column("summary", sa.Text()),
        sa.Column("findings", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("rule_checks", postgresql.JSONB(), nullable=False, server_default="[]"),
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
        sa.CheckConstraint("status IN ('COMPLETED','FAILED')", name="ck_kyc_reviews_status"),
        sa.CheckConstraint(
            "recommendation IS NULL OR recommendation IN ('VERIFY','REJECT','INSUFFICIENT_EVIDENCE')",
            name="ck_kyc_reviews_recommendation",
        ),
    )
    op.create_index("ix_kyc_reviews_customer_id_created_at", "kyc_reviews", ["customer_id", "created_at"])
    op.execute(
        "CREATE TRIGGER kyc_reviews_append_only BEFORE UPDATE OR DELETE ON kyc_reviews "
        "FOR EACH ROW EXECUTE FUNCTION forbid_mutation();"
    )
    op.create_table(
        "kyc_review_requests",
        sa.Column("customer_id", sa.Uuid(), primary_key=True),
        sa.Column("trigger", sa.String(32), nullable=False),
        sa.Column("due_at", _TS, nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(48)),
        sa.Column("requested_by", sa.String(64)),
        sa.Column("created_at", _TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_kyc_review_requests_due_at", "kyc_review_requests", ["due_at"])


def downgrade():
    op.drop_index("ix_kyc_review_requests_due_at", table_name="kyc_review_requests")
    op.drop_table("kyc_review_requests")
    op.execute("DROP TRIGGER IF EXISTS kyc_reviews_append_only ON kyc_reviews;")
    op.drop_index("ix_kyc_reviews_customer_id_created_at", table_name="kyc_reviews")
    op.drop_table("kyc_reviews")
