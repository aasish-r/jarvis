"""user_settings.surfaces: views the owner added to Home and Health (#573)

One JSON column, ``{"home": [[{view_id, props}]], "health": [[...]]}``: each
surface is a list of screens, each screen a list of added views. Existing rows
start empty. The downgrade drops the column and the arrangement with it.

Revision ID: 2026_12_13_user_settings_surfaces
Revises: 2026_12_13_drop_goal_progress_sentiment
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_12_13_user_settings_surfaces"
down_revision: str | Sequence[str] | None = "2026_12_13_drop_goal_progress_sentiment"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("user_settings") as batch:
        batch.add_column(
            sa.Column(
                "surfaces",
                sa.JSON(),
                nullable=False,
                server_default=sa.text("""'{"home": [], "health": []}'"""),
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("user_settings") as batch:
        batch.drop_column("surfaces")
