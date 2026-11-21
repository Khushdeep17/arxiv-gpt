"""drop_collections_and_chat_tables

Revision ID: h8d94e67f525
Revises: g7c83d56e414
Create Date: 2026-11-18 19:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'h8d94e67f525'
down_revision: Union[str, Sequence[str], None] = 'g7c83d56e414'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Drop unused collections, collection_papers, and chat_messages tables."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_tables = set(insp.get_table_names())

    if 'chat_messages' in existing_tables:
        op.drop_table('chat_messages')

    if 'collection_papers' in existing_tables:
        op.drop_table('collection_papers')

    if 'collections' in existing_tables:
        op.drop_table('collections')


def downgrade() -> None:
    """Recreate collections, collection_papers, and chat_messages tables."""
    op.create_table(
        'collections',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=True),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_collections_name', 'collections', ['name'], unique=False)
    op.create_index('ix_collections_user_id', 'collections', ['user_id'], unique=False)

    op.create_table(
        'collection_papers',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('collection_id', sa.Uuid(), nullable=False),
        sa.Column('paper_id', sa.Uuid(), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('added_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['collection_id'], ['collections.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['paper_id'], ['papers.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('collection_id', 'paper_id', name='uq_collection_paper'),
    )
    op.create_index('ix_collection_papers_collection_id', 'collection_papers', ['collection_id'], unique=False)
    op.create_index('ix_collection_papers_paper_id', 'collection_papers', ['paper_id'], unique=False)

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
    op.create_index('idx_chat_search_created', 'chat_messages', ['search_id', 'created_at'], unique=False)
    op.create_index('ix_chat_messages_search_id', 'chat_messages', ['search_id'], unique=False)
    op.create_index('ix_chat_messages_created_at', 'chat_messages', ['created_at'], unique=False)
