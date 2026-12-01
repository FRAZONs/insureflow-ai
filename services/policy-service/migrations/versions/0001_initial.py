"""initial policy schema: products, policies, policy_events, audit_log, outbox_events, processed_events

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

LINES = "('LIFE','HEALTH','MOTOR','TRAVEL')"
STATUSES = "('PENDING_REVIEW','PENDING_PAYMENT','ACTIVE','EXPIRED','CANCELLED','REJECTED')"


def upgrade():
    op.create_table(
        "products",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("line", sa.String(16), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("min_sum_insured_amount", sa.BigInteger(), nullable=False),
        sa.Column("max_sum_insured_amount", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("term_options_years", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("min_entry_age", sa.Integer(), nullable=False),
        sa.Column("max_entry_age", sa.Integer(), nullable=False),
        sa.Column("features", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("exclusions", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(f"line IN {LINES}", name="ck_products_line"),
        sa.CheckConstraint("min_sum_insured_amount >= 0", name="ck_products_min_si"),
        sa.CheckConstraint("max_sum_insured_amount >= min_sum_insured_amount", name="ck_products_si_bounds"),
        sa.CheckConstraint("max_entry_age >= min_entry_age", name="ck_products_age_bounds"),
    )
    op.create_index("ix_products_code", "products", ["code"], unique=True)
    op.create_index("ix_products_line", "products", ["line"])

    op.create_table(
        "policies",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("policy_number", sa.String(32), unique=True),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("quote_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("product_id", sa.Uuid(), sa.ForeignKey("products.id")),
        sa.Column("product_code", sa.String(40), nullable=False),
        sa.Column("product_name", sa.String(120)),
        sa.Column("product_line", sa.String(16), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("sum_insured_amount", sa.BigInteger(), nullable=False),
        sa.Column("premium_amount", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("term_years", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date()),
        sa.Column("end_date", sa.Date()),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("decision_reasons", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("review_reason", sa.String(500)),
        sa.Column("cancellation_reason", sa.String(500)),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("activated_at", sa.DateTime(timezone=True)),
        sa.Column("last_payment_id", sa.Uuid()),
        sa.Column("renewed_from_id", sa.Uuid(), sa.ForeignKey("policies.id")),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(f"status IN {STATUSES}", name="ck_policies_status"),
        sa.CheckConstraint(f"product_line IN {LINES}", name="ck_policies_line"),
        sa.CheckConstraint("premium_amount >= 0 AND sum_insured_amount >= 0", name="ck_policies_money"),
        sa.CheckConstraint("term_years >= 1", name="ck_policies_term"),
    )
    op.create_index("ix_policies_customer_id", "policies", ["customer_id"])
    op.create_index("ix_policies_status", "policies", ["status"])
    op.create_index("ix_policies_product_line", "policies", ["product_line"])
    # FR-POL-10: 6-digit running number for IF-{LINE}-{YYYY}-{NNNNNN}.
    op.execute("CREATE SEQUENCE policy_number_seq START 1 MAXVALUE 999999")

    op.create_table(
        "policy_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("policy_id", sa.Uuid(), sa.ForeignKey("policies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("from_status", sa.String(20)),
        sa.Column("to_status", sa.String(20)),
        sa.Column("details", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_policy_events_policy_id", "policy_events", ["policy_id"])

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

    op.create_table(
        "outbox_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("envelope", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("published_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_outbox_events_event_type", "outbox_events", ["event_type"])
    op.create_index("ix_outbox_events_published_at", "outbox_events", ["published_at"])

    op.create_table(
        "processed_events",
        sa.Column("event_id", sa.Uuid(), primary_key=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table("processed_events")
    op.drop_table("outbox_events")
    op.execute("DROP TRIGGER IF EXISTS audit_log_append_only ON audit_log;")
    op.execute("DROP FUNCTION IF EXISTS forbid_mutation();")
    op.drop_table("audit_log")
    op.drop_table("policy_events")
    op.execute("DROP SEQUENCE IF EXISTS policy_number_seq")
    op.drop_table("policies")
    op.drop_table("products")
