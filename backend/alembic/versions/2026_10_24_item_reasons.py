"""reasons live on the item; remove the disposition layer and stored missed

ADR-0035 supersedes the disposition-row half of ADR-0034:

- ``coaching_dispositions`` is dropped. A cancelled block's reason is its own
  ``time_blocks.cancellation_reason``; a skipped task's reason is its
  ``task_events`` row. There is no separate resolution record.
- The block status vocabulary loses ``missed``. Existing ``missed`` rows are
  backfilled to ``planned`` (a planned block whose end passed is derived
  "unanswered" at read time) and the check constraint tightens to
  ``planned | in_progress | done | cancelled``.
- ``session_feedback.missed_reason`` is dropped; there is no missed session to
  describe any more.

Downgrade restores the schema shape, not the history: the rows backfilled from
``missed`` cannot be told apart from ordinary planned rows, so they stay
``planned``, and the recreated ``coaching_dispositions`` table is empty.

Revision ID: 2026_10_24_item_reasons
Revises: 2026_10_23_tasks_board_columns
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_24_item_reasons"
down_revision: str | Sequence[str] | None = "2026_10_23_tasks_board_columns"
branch_labels = None
depends_on = None

DISPOSITIONS_RESOLVED_INDEX = "ix_coaching_dispositions_user_resolved"
DISPOSITIONS_RESOLUTION_DAY_INDEX = "ix_coaching_dispositions_user_resolution_day"
DISPOSITIONS_REF_TYPE_CONSTRAINT = "ck_coaching_dispositions_ref_type"
DISPOSITIONS_STATUS_CONSTRAINT = "ck_coaching_dispositions_status"
DISPOSITIONS_REF_UNIQUE = "uq_coaching_dispositions_user_ref"
BLOCK_STATUS_CONSTRAINT = "ck_time_blocks_status"


def _create_dispositions_table() -> None:
    """The pre-ADR-0035 table shape (as of 2026_10_22_disposition_resolution_day)."""
    op.create_table(
        "coaching_dispositions",
        sa.Column("ref_type", sa.String(length=20), nullable=False),
        sa.Column("ref_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(), nullable=False),
        sa.Column("resolution_day", sa.Date(), nullable=False),
        sa.Column("destination", sa.JSON(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "ref_type IN ('time_block', 'task', 'commitment')",
            name=DISPOSITIONS_REF_TYPE_CONSTRAINT,
        ),
        sa.CheckConstraint(
            "status IN ('done', 'moved', 'dropped')",
            name=DISPOSITIONS_STATUS_CONSTRAINT,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "ref_type", "ref_id", name=DISPOSITIONS_REF_UNIQUE
        ),
    )
    op.create_index(
        DISPOSITIONS_RESOLVED_INDEX,
        "coaching_dispositions",
        ["user_id", "resolved_at"],
        unique=False,
    )
    op.create_index(
        DISPOSITIONS_RESOLUTION_DAY_INDEX,
        "coaching_dispositions",
        ["user_id", "resolution_day"],
        unique=False,
    )


def upgrade() -> None:
    # 1. No stored missed: a planned-but-unanswered block is derived at read time.
    op.execute("UPDATE time_blocks SET status = 'planned' WHERE status = 'missed'")
    with op.batch_alter_table("time_blocks") as batch:
        batch.drop_constraint(BLOCK_STATUS_CONSTRAINT, type_="check")
        batch.create_check_constraint(
            BLOCK_STATUS_CONSTRAINT,
            "status IN ('planned', 'in_progress', 'done', 'cancelled')",
        )

    # 2. Session feedback no longer describes a missed session.
    with op.batch_alter_table("session_feedback") as batch:
        batch.drop_column("missed_reason")

    # 3. The disposition layer is gone; reasons live on the item.
    op.drop_index(DISPOSITIONS_RESOLVED_INDEX, table_name="coaching_dispositions")
    op.drop_index(DISPOSITIONS_RESOLUTION_DAY_INDEX, table_name="coaching_dispositions")
    op.drop_table("coaching_dispositions")


def downgrade() -> None:
    _create_dispositions_table()

    with op.batch_alter_table("session_feedback") as batch:
        batch.add_column(sa.Column("missed_reason", sa.String(length=50), nullable=True))

    with op.batch_alter_table("time_blocks") as batch:
        batch.drop_constraint(BLOCK_STATUS_CONSTRAINT, type_="check")
        batch.create_check_constraint(
            BLOCK_STATUS_CONSTRAINT,
            "status IN ('planned', 'in_progress', 'done', 'missed', 'cancelled')",
        )
