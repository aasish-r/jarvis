"""remember what journal mining already read, and store the method set

#181: mining must never process an unchanged entry twice, and the signal-state
row cannot carry a content hash. One tiny marker per ``(user, journal entry)``
records the hash that was mined; editing the entry changes it and the next pass
re-mines only that entry.

#184: the five optional strategies are data, so they live as a JSON column on
``user_settings`` with every method on by default. The four core rules are
structure and deliberately have no column.

Revision ID: 2026_10_20_journal_mining
Revises: 2026_10_20_digest_items
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_10_20_journal_mining"
down_revision: str | Sequence[str] | None = "2026_10_20_digest_items"
branch_labels = None
depends_on = None

_JOINED_METHODS_DEFAULT = (
    '{"anchor_if_then": true, "smallest_step": true, "obstacle_contrast": true, '
    '"coping_plan": true, "fresh_start": true}'
)


def upgrade() -> None:
    op.create_table(
        "journal_mine_markers",
        sa.Column("input_source_id", sa.String(length=36), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("mined_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["input_source_id"], ["input_sources.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "input_source_id", name="uq_journal_mine_markers_user_source"
        ),
    )
    op.create_index(
        "ix_journal_mine_markers_user", "journal_mine_markers", ["user_id"], unique=False
    )
    op.add_column(
        "user_settings",
        sa.Column(
            "coach_methods",
            sa.JSON(),
            nullable=False,
            server_default=sa.text(f"'{_JOINED_METHODS_DEFAULT}'"),
        ),
    )


def downgrade() -> None:
    op.drop_column("user_settings", "coach_methods")
    op.drop_index("ix_journal_mine_markers_user", table_name="journal_mine_markers")
    op.drop_table("journal_mine_markers")
