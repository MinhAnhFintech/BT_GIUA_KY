"""Persist reversible analysis visibility without deleting extraction results.

Revision ID: e28a6f20c113
Revises: d147f32ff490
"""
from alembic import op
import sqlalchemy as sa

revision = "e28a6f20c113"
down_revision = "d147f32ff490"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("company_documents", sa.Column("analysis_deleted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("company_documents", "analysis_deleted_at")
