"""add daily reflections and notification read state

Revision ID: 6792522efb80
Revises: 2026_07_30_whole_health_open_issues
Create Date: 2026-07-31 18:56:09.708527

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision: str = "6792522efb80"  # pragma: allowlist secret
down_revision: str | Sequence[str] | None = "2026_07_30_whole_health_open_issues"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "daily_reflections",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("narrative", sa.Text(), nullable=False),
        sa.Column("reflection_question", sa.Text(), nullable=False),
        sa.Column("push_level_used", sa.Integer(), nullable=False),
        sa.Column("generated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "date", name="uq_user_daily_reflection"),
    )
    bind = op.get_bind()
    duplicate_rows = bind.execute(
        sa.text(
            """
            SELECT id, user_id, kind, ref_id
            FROM notifications
            WHERE ref_id IS NOT NULL
            ORDER BY
                user_id,
                kind,
                ref_id,
                CASE status
                    WHEN 'pending' THEN 0
                    WHEN 'sent' THEN 1
                    WHEN 'failed' THEN 2
                    WHEN 'cancelled' THEN 3
                    ELSE 4
                END,
                created_at DESC,
                id DESC
            """
        )
    ).mappings()
    seen: set[tuple[str, str, str]] = set()
    for row in duplicate_rows:
        key = (row["user_id"], row["kind"], row["ref_id"])
        if key in seen:
            bind.execute(sa.text("DELETE FROM notifications WHERE id = :id"), {"id": row["id"]})
        else:
            seen.add(key)
    with op.batch_alter_table("notifications") as batch:
        batch.add_column(sa.Column("read_at", sa.DateTime(), nullable=True))
        batch.create_unique_constraint(
            "uq_notifications_user_kind_ref", ["user_id", "kind", "ref_id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("notifications") as batch:
        batch.drop_constraint("uq_notifications_user_kind_ref", type_="unique")
        batch.drop_column("read_at")
    op.drop_table("daily_reflections")
