"""drop user_settings.allow_destructive_actions

The destructive-actions permission gate is removed: a destructive Capability is
now always staged as a confirmation card and only runs on approval, with an
undo recorded when it declares one. There is no global permission switch.

Revision ID: 2026_09_26_drop_allow_destructive_actions
Revises: 2026_09_25_task_deleted_at
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_09_26_drop_allow_destructive_actions"
down_revision: str | Sequence[str] | None = "2026_09_25_task_deleted_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("user_settings", "allow_destructive_actions")


def downgrade() -> None:
    op.add_column(
        "user_settings",
        sa.Column(
            "allow_destructive_actions",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
