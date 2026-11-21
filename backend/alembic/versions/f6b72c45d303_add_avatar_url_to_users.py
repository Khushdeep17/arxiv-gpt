"""add_avatar_url_to_users

Revision ID: f6b72c45d303
Revises: e5a61b34c202
Create Date: 2026-11-18 17:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f6b72c45d303'
down_revision: Union[str, Sequence[str], None] = 'e5a61b34c202'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add avatar_url column to users table if not already present."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    columns = [c["name"] for c in insp.get_columns("users")]
    if "avatar_url" not in columns:
        op.add_column("users", sa.Column("avatar_url", sa.String(length=1024), nullable=True))


def downgrade() -> None:
    """Drop avatar_url column from users table."""
    op.drop_column("users", "avatar_url")
