"""claim_documents.sha256: file hash for duplicate-document signals (FR-CLM-10)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    # NULL for documents uploaded before this migration: they are simply not compared.
    op.add_column("claim_documents", sa.Column("sha256", sa.String(64)))
    op.create_index("ix_claim_documents_sha256", "claim_documents", ["sha256"])


def downgrade():
    op.drop_index("ix_claim_documents_sha256", table_name="claim_documents")
    op.drop_column("claim_documents", "sha256")
