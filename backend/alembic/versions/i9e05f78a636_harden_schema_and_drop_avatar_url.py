"""harden_schema_and_drop_avatar_url

Revision ID: i9e05f78a636
Revises: h8d94e67f525
Create Date: 2026-11-26 19:50:00.000000

"""
from typing import Sequence, Union
import json

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "i9e05f78a636"
down_revision: Union[str, Sequence[str], None] = "h8d94e67f525"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
}


def upgrade() -> None:
    """Drop avatar_url, add composite indexes, enforce CASCADE search cleanup, widen citation, and use JSONB on Postgres."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    dialect = bind.dialect.name

    # 1. Drop legacy users.avatar_url column if present
    user_cols = {c["name"] for c in insp.get_columns("users")}
    if "avatar_url" in user_cols:
        with op.batch_alter_table("users") as batch_op:
            batch_op.drop_column("avatar_url")

    # 2. Remove any malformed NULL-owner rows in saved_papers, then enforce nullable=False + composite index
    bind.execute(sa.text("DELETE FROM saved_papers WHERE user_id IS NULL"))
    saved_indexes = {idx["name"] for idx in insp.get_indexes("saved_papers")}
    with op.batch_alter_table("saved_papers") as batch_op:
        batch_op.alter_column(
            "user_id",
            existing_type=sa.Uuid(),
            nullable=False,
        )
        if "idx_saved_papers_user_saved_at" not in saved_indexes:
            batch_op.create_index("idx_saved_papers_user_saved_at", ["user_id", "saved_at"])

    # 3. Clean degraded fallback summary stubs (empty contributions, methods & results) so cache never replays broken rows
    fallback_rows = bind.execute(
        sa.text(
            "SELECT id, key_contributions, methods, results FROM summaries "
            "WHERE why_it_matters IN ("
            "'Review the linked arXiv paper for complete methodology and experimental results.', "
            "'See paper.'"
            ")"
        )
    ).fetchall()
    poisoned_ids = []
    for row in fallback_rows:
        def _is_empty(val):
            if val is None or val == [] or val == "[]":
                return True
            if isinstance(val, str):
                try:
                    parsed = json.loads(val)
                    return not parsed
                except Exception:
                    return False
            return False

        if _is_empty(row[1]) and _is_empty(row[2]) and _is_empty(row[3]):
            poisoned_ids.append(row[0])

    for pid in poisoned_ids:
        bind.execute(sa.text("DELETE FROM summaries WHERE id = :id"), {"id": pid})

    # 4. Widen summaries.citation to Text
    with op.batch_alter_table("summaries") as batch_op:
        batch_op.alter_column(
            "citation",
            existing_type=sa.String(length=512),
            type_=sa.Text(),
            existing_nullable=False,
        )

    # 5. Update searches.user_id FK from SET NULL -> CASCADE + add composite index & max_results check constraint
    search_indexes = {idx["name"] for idx in insp.get_indexes("searches")}
    search_checks = {ck["name"] for ck in insp.get_check_constraints("searches")}
    search_fks = [
        fk for fk in insp.get_foreign_keys("searches") if fk.get("constrained_columns") == ["user_id"]
    ]

    if dialect == "postgresql":
        for fk in search_fks:
            ondelete = (fk.get("options") or {}).get("ondelete")
            if fk.get("name") and ondelete != "CASCADE":
                op.drop_constraint(fk["name"], "searches", type_="foreignkey")
                op.create_foreign_key(
                    "fk_searches_user_id_users",
                    "searches",
                    "users",
                    ["user_id"],
                    ["id"],
                    ondelete="CASCADE",
                )
        if "idx_searches_user_pinned_created" not in search_indexes:
            op.create_index("idx_searches_user_pinned_created", "searches", ["user_id", "is_pinned", "created_at"])
        if "ck_searches_max_results_range" not in search_checks:
            op.create_check_constraint(
                "ck_searches_max_results_range",
                "searches",
                "max_results >= 1 AND max_results <= 50",
            )

        # Convert generic JSON -> native JSONB safely on PostgreSQL
        json_targets = [
            ("papers", "authors"),
            ("summaries", "key_contributions"),
            ("summaries", "methods"),
            ("summaries", "results"),
            ("searches", "synthesis"),
        ]
        for table_name, col_name in json_targets:
            col_meta = next((c for c in insp.get_columns(table_name) if c["name"] == col_name), None)
            if col_meta and "jsonb" not in str(col_meta["type"]).lower():
                op.execute(
                    sa.text(
                        f"ALTER TABLE {table_name} ALTER COLUMN {col_name} "
                        f"TYPE jsonb USING {col_name}::jsonb"
                    )
                )
    else:
        with op.batch_alter_table("searches", recreate="always", naming_convention=_CONVENTION) as batch_op:
            for fk in search_fks:
                fk_name = fk.get("name") or "fk_searches_user_id_users"
                batch_op.drop_constraint(fk_name, type_="foreignkey")
            batch_op.create_foreign_key(
                "fk_searches_user_id_users",
                "users",
                ["user_id"],
                ["id"],
                ondelete="CASCADE",
            )
            if "idx_searches_user_pinned_created" not in search_indexes:
                batch_op.create_index("idx_searches_user_pinned_created", ["user_id", "is_pinned", "created_at"])
            if "ck_searches_max_results_range" not in search_checks:
                batch_op.create_check_constraint(
                    "ck_searches_max_results_range",
                    "max_results >= 1 AND max_results <= 50",
                )


def downgrade() -> None:
    """Revert schema hardening and restore users.avatar_url column."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    dialect = bind.dialect.name

    search_indexes = {idx["name"] for idx in insp.get_indexes("searches")}
    search_checks = {ck["name"] for ck in insp.get_check_constraints("searches")}
    if dialect == "postgresql":
        if "ck_searches_max_results_range" in search_checks:
            op.drop_constraint("ck_searches_max_results_range", "searches", type_="check")
        if "idx_searches_user_pinned_created" in search_indexes:
            op.drop_index("idx_searches_user_pinned_created", table_name="searches")
        op.drop_constraint("fk_searches_user_id_users", "searches", type_="foreignkey")
        op.create_foreign_key(
            "fk_searches_user_id_users",
            "searches",
            "users",
            ["user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        for table_name, col_name in [
            ("papers", "authors"),
            ("summaries", "key_contributions"),
            ("summaries", "methods"),
            ("summaries", "results"),
            ("searches", "synthesis"),
        ]:
            op.execute(sa.text(f"ALTER TABLE {table_name} ALTER COLUMN {col_name} TYPE json USING {col_name}::json"))
    else:
        with op.batch_alter_table("searches", recreate="always", naming_convention=_CONVENTION) as batch_op:
            if "ck_searches_max_results_range" in search_checks:
                batch_op.drop_constraint("ck_searches_max_results_range", type_="check")
            if "idx_searches_user_pinned_created" in search_indexes:
                batch_op.drop_index("idx_searches_user_pinned_created")
            batch_op.drop_constraint("fk_searches_user_id_users", type_="foreignkey")
            batch_op.create_foreign_key(
                "fk_searches_user_id_users",
                "users",
                ["user_id"],
                ["id"],
                ondelete="SET NULL",
            )

    with op.batch_alter_table("summaries") as batch_op:
        batch_op.alter_column(
            "citation",
            existing_type=sa.Text(),
            type_=sa.String(length=512),
            existing_nullable=False,
        )

    saved_indexes = {idx["name"] for idx in insp.get_indexes("saved_papers")}
    with op.batch_alter_table("saved_papers") as batch_op:
        if "idx_saved_papers_user_saved_at" in saved_indexes:
            batch_op.drop_index("idx_saved_papers_user_saved_at")
        batch_op.alter_column(
            "user_id",
            existing_type=sa.Uuid(),
            nullable=True,
        )

    user_cols = {c["name"] for c in insp.get_columns("users")}
    if "avatar_url" not in user_cols:
        with op.batch_alter_table("users") as batch_op:
            batch_op.add_column(sa.Column("avatar_url", sa.String(length=1024), nullable=True))
