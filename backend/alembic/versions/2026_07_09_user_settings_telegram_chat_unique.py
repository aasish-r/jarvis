"""Deduplicate and unique-ify telegram chat links on user_settings

Revision ID: 2026_07_09_user_settings_telegram_chat_unique
Revises: 7b52e22049c6
Create Date: 2026-07-09 09:45:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "2026_07_09_user_settings_telegram_chat_unique"
down_revision: Union[str, Sequence[str], None] = "7b52e22049c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    rows = (
        bind.execute(
            sa.text(
                """
                SELECT id, telegram_chat_id
                FROM user_settings
                WHERE telegram_chat_id IS NOT NULL
                ORDER BY telegram_chat_id, created_at DESC, updated_at DESC, id DESC
                """
            )
        )
        .mappings()
        .all()
    )

    seen_chat_ids: set[str] = set()
    for row in rows:
        chat_id = row["telegram_chat_id"]
        if chat_id in seen_chat_ids:
            bind.execute(
                sa.text("UPDATE user_settings SET telegram_chat_id = NULL WHERE id = :id"),
                {"id": row["id"]},
            )
        else:
            seen_chat_ids.add(chat_id)

    with op.batch_alter_table("user_settings", schema=None) as batch_op:
        batch_op.create_unique_constraint(
            "uq_user_settings_telegram_chat_id",
            ["telegram_chat_id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("user_settings", schema=None) as batch_op:
        batch_op.drop_constraint("uq_user_settings_telegram_chat_id", type_="unique")
