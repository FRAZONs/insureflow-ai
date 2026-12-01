"""initial customer schema: customers, addresses, kyc_documents, audit_log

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
        "customers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=False),
        sa.Column("gender", sa.String(8), nullable=False),
        sa.Column("smoker", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("annual_income_band", sa.String(16), nullable=False),
        sa.Column("occupation", sa.String(100)),
        sa.Column("kyc_status", sa.String(16), nullable=False, server_default="NOT_STARTED"),
        sa.Column("kyc_rejection_reason", sa.String(500)),
        sa.Column("kyc_reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("assigned_agent_id", sa.Uuid()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("gender IN ('MALE','FEMALE','OTHER')", name="ck_customers_gender"),
        sa.CheckConstraint(
            "annual_income_band IN ('BELOW_5L','5L_10L','10L_25L','ABOVE_25L')", name="ck_customers_income_band"
        ),
        sa.CheckConstraint(
            "kyc_status IN ('NOT_STARTED','PENDING','VERIFIED','REJECTED')", name="ck_customers_kyc_status"
        ),
    )
    op.create_index("ix_customers_email", "customers", ["email"])
    op.create_index("ix_customers_kyc_status", "customers", ["kyc_status"])
    op.create_index("ix_customers_assigned_agent_id", "customers", ["assigned_agent_id"])
    op.create_index("ix_customers_created_at", "customers", ["created_at"])

    op.create_table(
        "addresses",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("customer_id", sa.Uuid(), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("type", sa.String(16), nullable=False, server_default="RESIDENTIAL"),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("line1", sa.String(200), nullable=False),
        sa.Column("line2", sa.String(200)),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("state", sa.String(100), nullable=False),
        sa.Column("pincode", sa.String(6), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("type IN ('RESIDENTIAL','MAILING')", name="ck_addresses_type"),
    )
    op.create_index("ix_addresses_customer_id", "addresses", ["customer_id"])
    # FR-CUS-03: at most one primary address per customer.
    op.create_index(
        "uq_addresses_one_primary",
        "addresses",
        ["customer_id"],
        unique=True,
        postgresql_where=sa.text("is_primary"),
    )

    op.create_table(
        "kyc_documents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("customer_id", sa.Uuid(), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("doc_type", sa.String(32), nullable=False),
        sa.Column("id_number_masked", sa.String(32)),
        sa.Column("storage_key", sa.String(255), nullable=False, unique=True),
        sa.Column("mime_type", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("original_filename", sa.String(255)),
        sa.Column("uploaded_by", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "doc_type IN ('AADHAAR','PAN','PASSPORT','DRIVING_LICENSE','ADDRESS_PROOF')", name="ck_kyc_documents_type"
        ),
    )
    op.create_index("ix_kyc_documents_customer_id", "kyc_documents", ["customer_id"])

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
    op.drop_table("kyc_documents")
    op.drop_table("addresses")
    op.drop_table("customers")
