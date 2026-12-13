"""drop user_settings.enabled_widgets: the backend Widgets are gone (#578)

Revision ID: 2026_12_13_drop_enabled_widgets
Revises: 2026_12_13_drop_goal_progress_sentiment
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_12_13_drop_enabled_widgets"
down_revision: str | Sequence[str] | None = "2026_12_13_drop_goal_progress_sentiment"
branch_labels = None
depends_on = None

_DEFAULT = '["yesterday", "open_loops", "body_today", "week_question"]'


def upgrade() -> None:
    with op.batch_alter_table("user_settings") as batch_op:
        batch_op.drop_column("enabled_widgets")


def downgrade() -> None:
    with op.batch_alter_table("user_settings") as batch_op:
        batch_op.add_column(
            sa.Column("enabled_widgets", sa.JSON(), nullable=False, server_default=_DEFAULT)
        )
