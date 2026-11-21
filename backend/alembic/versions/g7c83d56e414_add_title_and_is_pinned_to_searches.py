"""add_title_and_is_pinned_to_searches

Revision ID: g7c83d56e414
Revises: f6b72c45d303
Create Date: 2026-11-18 17:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'g7c83d56e414'
down_revision: Union[str, Sequence[str], None] = 'f6b72c45d303'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add title and is_pinned columns to searches table."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    columns = [c["name"] for c in insp.get_columns("searches")]
    if "title" not in columns:
        op.add_column("searches", sa.Column("title", sa.String(length=512), nullable=True))
    if "is_pinned" not in columns:
        op.add_column(
            "searches",
            sa.Column("is_pinned", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        )


def downgrade() -> None:
    """Drop title and is_pinned columns from searches table."""
    op.drop_column("searches", "is_pinned")
    op.drop_column("searches", "title")
