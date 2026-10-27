"""add the quota cadence to the task series anchor (#272, T1)

A quota ("3 times a week, any day") is a **cadence**, not a new noun: the same
``task_series`` anchor gains ``cadence`` (``date_set`` by default), ``period``
(``week``) and ``target_count``. A quota series pre-creates no occurrence rows;
each completion is an ordinary done row created on the day it happened, and it
carries ``tasks.quota_target`` — the target in force at that moment, so changing
the target later cannot rewrite a past week that has completions.

No backfill: every existing series is ``date_set`` by server default, so existing
behaviour is byte-identical. The materializer and the Missed rule only ever see
``date_set`` series / done rows respectively, so a quota can never be "Missed".

Revision ID: 2026_10_27_task_quota
Revises: 2026_10_26_drop_journal_mining
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_27_task_quota"
down_revision: str | Sequence[str] | None = "2026_10_26_drop_journal_mining"
branch_labels = None
depends_on = None

QUOTA_TARGET_CHECK = "ck_task_series_target_count_positive"


def upgrade() -> None:
    with op.batch_alter_table("task_series") as batch:
        batch.add_column(
            sa.Column("cadence", sa.String(length=20), nullable=False, server_default="date_set")
        )
        batch.add_column(sa.Column("period", sa.String(length=10), nullable=True))
        batch.add_column(sa.Column("target_count", sa.Integer(), nullable=True))
        batch.create_check_constraint(
            QUOTA_TARGET_CHECK, "target_count IS NULL OR target_count >= 1"
        )
    with op.batch_alter_table("tasks") as batch:
        batch.add_column(sa.Column("quota_target", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("tasks") as batch:
        batch.drop_column("quota_target")
    with op.batch_alter_table("task_series") as batch:
        batch.drop_constraint(QUOTA_TARGET_CHECK, type_="check")
        batch.drop_column("target_count")
        batch.drop_column("period")
        batch.drop_column("cadence")
