"""add password reset fields to users

The emailed temporary-password flow needs two per-user facts:

- ``must_change_password`` — an emailed temporary password was issued, so login
  must hand out a token scoped to the change-password endpoints.
- ``password_reset_requested_at`` — when the last temporary password went out,
  which enforces ``settings.password_reset_cooldown_seconds``.

Revision ID: 2026_10_25_password_reset
Revises: 2026_10_24_item_reasons
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_25_password_reset"
down_revision: str | Sequence[str] | None = "2026_10_24_item_reasons"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "must_change_password", sa.Boolean(), nullable=False, server_default=sa.text("0")
        ),
    )
    op.add_column("users", sa.Column("password_reset_requested_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "password_reset_requested_at")
    op.drop_column("users", "must_change_password")
