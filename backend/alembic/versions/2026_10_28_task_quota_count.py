"""count the completions a quota log row records (#310, T10)

A quota still writes **one ordinary done row per local day**; "two sessions
today" is that one row with ``quota_count = 2`` rather than two rows. Counting
reads sum the column instead of counting rows, so a month cadence and a doubled
day are both expressible without a second table, a second status or a
uniqueness-exception index.

Additive and nullable: every existing row (including quota completions written
before this revision) keeps ``quota_count NULL``, which the reads treat as 1 —
so no backfill is needed and nothing changes for a date-set or one-off task.

Revision ID: 2026_10_28_task_quota_count
Revises: 2026_10_27_memory_enabled
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_28_task_quota_count"
down_revision: str | Sequence[str] | None = "2026_10_27_memory_enabled"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("tasks") as batch:
        batch.add_column(sa.Column("quota_count", sa.Integer(), nullable=True))
        batch.create_check_constraint(
            "ck_tasks_quota_count_positive", "quota_count IS NULL OR quota_count >= 1"
        )


def downgrade() -> None:
    with op.batch_alter_table("tasks") as batch:
        batch.drop_constraint("ck_tasks_quota_count_positive", type_="check")
        batch.drop_column("quota_count")
