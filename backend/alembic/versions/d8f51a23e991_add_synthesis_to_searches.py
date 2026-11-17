"""add_synthesis_to_searches

Revision ID: d8f51a23e991
Revises: c7e48b12f6a9
Create Date: 2026-11-13 17:59:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd8f51a23e991'
down_revision: Union[str, Sequence[str], None] = 'c7e48b12f6a9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema: add nullable JSON synthesis column to searches table."""
    with op.batch_alter_table('searches') as batch_op:
        batch_op.add_column(
            sa.Column('synthesis', sa.JSON(), nullable=True)
        )


def downgrade() -> None:
    """Downgrade schema: drop synthesis column from searches table."""
    with op.batch_alter_table('searches') as batch_op:
        batch_op.drop_column('synthesis')
