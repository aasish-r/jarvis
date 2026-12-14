"""A capture candidate keeps the time of day its alert states

``finance_capture_candidates.stated_time`` is the time the bank's alert says the
money moved ("10:17:09", 24-hour), set only when the body states the time the model
read (``verify.stated_time``). The matcher uses it to tell two payments apart: two
ATM withdrawals of the same amount on one account and day, a minute apart, used to
merge as one ("same account, amount, day and merchant"). Nullable: older candidates
and alerts with no time have none, and tell nothing apart.

Revision ID: 2026_12_14_finance_candidate_stated_time
Revises: 2026_12_14_soft_delete_health_goals_notes
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_12_14_finance_candidate_stated_time"
down_revision: str | Sequence[str] | None = "2026_12_14_soft_delete_health_goals_notes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("finance_capture_candidates") as batch:
        batch.add_column(sa.Column("stated_time", sa.String(8), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("finance_capture_candidates") as batch:
        batch.drop_column("stated_time")
