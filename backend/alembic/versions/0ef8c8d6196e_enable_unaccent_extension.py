"""enable unaccent extension

Revision ID: 0ef8c8d6196e
Revises: 0d358f3259b2
Create Date: 2026-10-13 01:30:02.022437

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0ef8c8d6196e'
down_revision: Union[str, Sequence[str], None] = '0d358f3259b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Search company names without Vietnamese diacritics ("sua" matches "Sữa")
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP EXTENSION IF EXISTS unaccent")
