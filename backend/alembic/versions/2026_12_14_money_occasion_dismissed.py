"""Money: days the owner said "Not together" to the one-occasion card (#574).

``user_settings.money_occasion_dismissed`` is a JSON list of ISO days. The Money
page's derived "N payments on Sat 12 Dec, one occasion?" card stays hidden for
a day in that list.

Revision ID: 2026_12_14_money_occasion_dismissed
Revises: 2026_12_13_drop_goal_progress_sentiment
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_12_14_money_occasion_dismissed"
down_revision: str | Sequence[str] | None = "2026_12_13_drop_goal_progress_sentiment"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("user_settings") as batch:
        batch.add_column(
            sa.Column(
                "money_occasion_dismissed",
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'[]'"),
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("user_settings") as batch:
        batch.drop_column("money_occasion_dismissed")
