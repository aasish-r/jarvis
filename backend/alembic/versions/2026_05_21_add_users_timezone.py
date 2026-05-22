"""add users.timezone — Phase 5 timezone foundation

Revision ID: tz_users_2605
Revises: wellbeing_v1
Create Date: 2026-05-21

Adds the IANA timezone column to ``users``. Default ``Asia/Kolkata`` per D-02/D-03
(India-only deployment for v2.0a). Server default backfills the existing single user
on column add — no data-migration step required.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "tz_users_2605"  # pragma: allowlist secret
down_revision: str | Sequence[str] | None = "wellbeing_v1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "timezone",
            sa.String(length=64),
            nullable=False,
            server_default="Asia/Kolkata",
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "timezone")
