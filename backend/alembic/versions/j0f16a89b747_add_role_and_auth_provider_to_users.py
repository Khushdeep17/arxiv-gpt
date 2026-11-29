"""add_role_and_auth_provider_to_users

Revision ID: j0f16a89b747
Revises: i9e05f78a636
Create Date: 2026-11-27 11:34:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "j0f16a89b747"
down_revision: Union[str, Sequence[str], None] = "i9e05f78a636"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add role, auth_provider columns and make hashed_password nullable on users table.

    Data-safe:
    - role defaults to 'user' for all existing rows.
    - auth_provider defaults to 'local' for all existing rows (they all use email+password).
    - hashed_password remains NOT NULL via server_default; existing rows already have values.
    """
    bind = op.get_bind()
    insp = sa.inspect(bind)
    user_cols = {c["name"] for c in insp.get_columns("users")}

    with op.batch_alter_table("users", recreate="auto") as batch_op:
        # Add role column if not present
        if "role" not in user_cols:
            batch_op.add_column(
                sa.Column(
                    "role",
                    sa.String(length=50),
                    nullable=False,
                    server_default="user",
                )
            )

        # Add auth_provider column if not present
        if "auth_provider" not in user_cols:
            batch_op.add_column(
                sa.Column(
                    "auth_provider",
                    sa.String(length=50),
                    nullable=False,
                    server_default="local",
                )
            )

        # Make hashed_password nullable (OAuth users have no local password)
        if "hashed_password" in user_cols:
            batch_op.alter_column(
                "hashed_password",
                existing_type=sa.String(length=255),
                nullable=True,
            )


def downgrade() -> None:
    """Revert: remove role and auth_provider, restore hashed_password to NOT NULL."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    user_cols = {c["name"] for c in insp.get_columns("users")}

    # Before making hashed_password NOT NULL again, replace any NULLs with a placeholder
    bind.execute(
        sa.text(
            "UPDATE users SET hashed_password = '__oauth_no_password__' WHERE hashed_password IS NULL"
        )
    )

    with op.batch_alter_table("users", recreate="auto") as batch_op:
        if "auth_provider" in user_cols:
            batch_op.drop_column("auth_provider")
        if "role" in user_cols:
            batch_op.drop_column("role")
        batch_op.alter_column(
            "hashed_password",
            existing_type=sa.String(length=255),
            nullable=False,
        )
