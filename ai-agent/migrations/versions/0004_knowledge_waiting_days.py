"""knowledge_documents.initial_waiting_days: illness waiting period from a policy wording's front matter (FR-AI-13)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("knowledge_documents", sa.Column("initial_waiting_days", sa.Integer()))
    op.create_check_constraint(
        "ck_knowledge_documents_waiting_days",
        "knowledge_documents",
        "initial_waiting_days IS NULL OR (initial_waiting_days BETWEEN 0 AND 3650 AND doc_type = 'POLICY_WORDING')",
    )


def downgrade():
    op.drop_constraint("ck_knowledge_documents_waiting_days", "knowledge_documents", type_="check")
    op.drop_column("knowledge_documents", "initial_waiting_days")
