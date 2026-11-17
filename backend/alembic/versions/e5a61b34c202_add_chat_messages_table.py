"""add_chat_messages_table

Revision ID: e5a61b34c202
Revises: d8f51a23e991
Create Date: 2026-11-13 18:18:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e5a61b34c202'
down_revision: Union[str, Sequence[str], None] = 'd8f51a23e991'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema: create chat_messages table for conversational session memory."""
    op.create_table(
        'chat_messages',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('search_id', sa.Uuid(), nullable=False),
        sa.Column('role', sa.String(length=32), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('citations', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['search_id'], ['searches.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'idx_chat_search_created',
        'chat_messages',
        ['search_id', 'created_at'],
        unique=False,
    )
    op.create_index(
        op.f('ix_chat_messages_search_id'),
        'chat_messages',
        ['search_id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_chat_messages_created_at'),
        'chat_messages',
        ['created_at'],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema: drop chat_messages table."""
    op.drop_index(op.f('ix_chat_messages_created_at'), table_name='chat_messages')
    op.drop_index(op.f('ix_chat_messages_search_id'), table_name='chat_messages')
    op.drop_index('idx_chat_search_created', table_name='chat_messages')
    op.drop_table('chat_messages')
