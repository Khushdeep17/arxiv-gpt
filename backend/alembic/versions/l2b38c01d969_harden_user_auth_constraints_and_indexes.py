"""harden_user_auth_constraints_and_indexes

Revision ID: l2b38c01d969
Revises: k1a27b90c858
Create Date: 2026-11-27 22:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "l2b38c01d969"
down_revision: Union[str, Sequence[str], None] = "k1a27b90c858"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_USER_CHECK_CONSTRAINTS = (
    ("ck_users_role_valid", "role IN ('user', 'admin')"),
    ("ck_users_auth_provider_valid", "auth_provider IN ('local', 'google')"),
    ("ck_users_local_requires_password", "auth_provider <> 'local' OR hashed_password IS NOT NULL"),
)


def _ensure_lower_email_index(bind) -> None:
    """Recreate functional lowercase-email unique index if batch table rebuild removed it."""
    if bind.dialect.name == "sqlite":
        exists = (
            bind.execute(
                sa.text(
                    "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = 'uq_users_lower_email'"
                )
            ).first()
            is not None
        )
    else:
        existing_indexes = {idx["name"] for idx in sa.inspect(bind).get_indexes("users")}
        exists = "uq_users_lower_email" in existing_indexes

    if not exists:
        op.create_index(
            "uq_users_lower_email",
            "users",
            [sa.text("LOWER(email)")],
            unique=True,
        )


def upgrade() -> None:
    """Enforce auth/RBAC CHECK constraints on users and index searches.pdf_filename."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    dialect = bind.dialect.name

    # Defensively sanitize any legacy out-of-range values before applying CHECK constraints
    bind.execute(sa.text("UPDATE users SET role = 'user' WHERE role IS NULL OR role NOT IN ('user', 'admin')"))
    bind.execute(
        sa.text(
            "UPDATE users SET auth_provider = 'google' "
            "WHERE auth_provider = 'local' AND hashed_password IS NULL"
        )
    )
    bind.execute(
        sa.text(
            "UPDATE users SET auth_provider = 'local' "
            "WHERE auth_provider IS NULL OR auth_provider NOT IN ('local', 'google')"
        )
    )

    existing_cks = {ck["name"] for ck in insp.get_check_constraints("users")}
    missing_cks = [(name, sql) for name, sql in _USER_CHECK_CONSTRAINTS if name not in existing_cks]

    if missing_cks:
        if dialect == "postgresql":
            for name, sql in missing_cks:
                op.create_check_constraint(name, "users", sql)
        else:
            with op.batch_alter_table("users", recreate="auto") as batch_op:
                for name, sql in missing_cks:
                    batch_op.create_check_constraint(name, sql)

    _ensure_lower_email_index(bind)

    search_indexes = {idx["name"] for idx in insp.get_indexes("searches")}
    if "ix_searches_pdf_filename" not in search_indexes:
        op.create_index("ix_searches_pdf_filename", "searches", ["pdf_filename"], unique=False)


def downgrade() -> None:
    """Remove auth/RBAC CHECK constraints on users and searches.pdf_filename index."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    dialect = bind.dialect.name

    search_indexes = {idx["name"] for idx in insp.get_indexes("searches")}
    if "ix_searches_pdf_filename" in search_indexes:
        op.drop_index("ix_searches_pdf_filename", table_name="searches")

    existing_cks = {ck["name"] for ck in insp.get_check_constraints("users")}
    present_cks = [name for name, _ in reversed(_USER_CHECK_CONSTRAINTS) if name in existing_cks]

    if present_cks:
        if dialect == "postgresql":
            for name in present_cks:
                op.drop_constraint(name, "users", type_="check")
        else:
            with op.batch_alter_table("users", recreate="auto") as batch_op:
                for name in present_cks:
                    batch_op.drop_constraint(name, type_="check")

    _ensure_lower_email_index(bind)
