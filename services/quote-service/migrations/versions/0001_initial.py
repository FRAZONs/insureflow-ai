"""initial quote schema: quotes, audit_log

Revision ID: 0001
Revises:
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "quotes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("product_code", sa.String(64), nullable=False),
        sa.Column("product_line", sa.String(16), nullable=False),
        sa.Column("sum_insured_amount", sa.BigInteger(), nullable=False),
        sa.Column("premium_amount", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.CHAR(3), nullable=False, server_default="INR"),
        sa.Column("term_years", sa.Integer(), nullable=False),
        sa.Column("breakdown", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("decision_reasons", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("risk_inputs", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("rule_version", sa.Integer(), nullable=False),
        sa.Column("profile_unverified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("policy_id", sa.Uuid()),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.Column("converted_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint("product_line IN ('LIFE','HEALTH','MOTOR','TRAVEL')", name="ck_quotes_line"),
        sa.CheckConstraint("decision IN ('ELIGIBLE','REFER','DECLINE')", name="ck_quotes_decision"),
        sa.CheckConstraint("status IN ('OPEN','ACCEPTED','CONVERTED','EXPIRED','WITHDRAWN')", name="ck_quotes_status"),
        sa.CheckConstraint("sum_insured_amount > 0 AND premium_amount >= 0", name="ck_quotes_money"),
    )
    op.create_index("ix_quotes_customer_id", "quotes", ["customer_id"])
    op.create_index("ix_quotes_status", "quotes", ["status"])
    op.create_index("ix_quotes_decision", "quotes", ["decision"])

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("actor_id", sa.String(64)),
        sa.Column("actor_role", sa.String(16)),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("resource_type", sa.String(32), nullable=False),
        sa.Column("resource_id", sa.String(64)),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("request_id", sa.String(64)),
        sa.Column("details", postgresql.JSONB(), nullable=False, server_default="{}"),
    )
    op.create_index("ix_audit_log_occurred_at", "audit_log", ["occurred_at"])
    op.create_index("ix_audit_log_action", "audit_log", ["action"])

    # NFR-17: audit rows are append-only regardless of which role owns the table.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION forbid_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'table % is append-only', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        "CREATE TRIGGER audit_log_append_only BEFORE UPDATE OR DELETE ON audit_log "
        "FOR EACH ROW EXECUTE FUNCTION forbid_mutation();"
    )


def downgrade():
    op.execute("DROP TRIGGER IF EXISTS audit_log_append_only ON audit_log;")
    op.execute("DROP FUNCTION IF EXISTS forbid_mutation();")
    op.drop_table("audit_log")
    op.drop_table("quotes")
