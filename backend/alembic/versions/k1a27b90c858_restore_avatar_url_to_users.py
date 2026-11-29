"""restore_avatar_url_to_users

Revision ID: k1a27b90c858
Revises: j0f16a89b747
Create Date: 2026-11-27 14:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "k1a27b90c858"
down_revision: Union[str, Sequence[str], None] = "j0f16a89b747"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Restore avatar_url column (Text) on users for profile pictures & Google avatars."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    user_cols = {c["name"] for c in insp.get_columns("users")}

    if "avatar_url" not in user_cols:
        with op.batch_alter_table("users", recreate="auto") as batch_op:
            batch_op.add_column(sa.Column("avatar_url", sa.Text(), nullable=True))


def downgrade() -> None:
    """Remove avatar_url column from users."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    user_cols = {c["name"] for c in insp.get_columns("users")}

    if "avatar_url" in user_cols:
        with op.batch_alter_table("users", recreate="auto") as batch_op:
            batch_op.drop_column("avatar_url")
