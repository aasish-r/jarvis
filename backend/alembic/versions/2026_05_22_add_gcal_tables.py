"""add gcal_connections + gcal_calendars — Phase 8 Google Calendar OAuth

Revision ID: gcal_v1
Revises: guidelines_2607
Create Date: 2026-05-22

Creates the two tables that back the GCal OAuth domain:
  - gcal_connections (one row per user, refresh token Fernet-encrypted at rest)
  - gcal_calendars   (per-calendar selection state for the multi-calendar picker)

NOTE on down_revision: PLAN.md specified ``tz_users_2605`` (Phase 5) as the parent,
but Phase 7's ``guidelines_2607`` migration landed first in this branch's history.
Pointing at ``guidelines_2607`` keeps the alembic chain linear (Rule 3 — blocking
issue, no schema impact). This adjustment is documented in 08-01-SUMMARY.md.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "gcal_v1"  # pragma: allowlist secret
down_revision: str | Sequence[str] | None = "guidelines_2607"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "gcal_connections",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("refresh_token_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default="active",
        ),
        sa.Column(
            "connected_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("last_refreshed_at", sa.DateTime(), nullable=True),
        sa.Column("last_pinged_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_gcal_connections_user_id"),
    )
    op.create_index(
        "idx_gcal_connections_user_id",
        "gcal_connections",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "gcal_calendars",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("google_calendar_id", sa.String(length=255), nullable=False),
        sa.Column("summary", sa.String(length=255), nullable=False),
        sa.Column("access_role", sa.String(length=32), nullable=False),
        sa.Column(
            "is_primary",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("background_color", sa.String(length=16), nullable=True),
        sa.Column(
            "selected",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "synced_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "google_calendar_id", name="uq_gcal_cal_user_calid"),
    )
    op.create_index(
        "idx_gcal_calendars_user_id",
        "gcal_calendars",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("idx_gcal_calendars_user_id", table_name="gcal_calendars")
    op.drop_table("gcal_calendars")
    op.drop_index("idx_gcal_connections_user_id", table_name="gcal_connections")
    op.drop_table("gcal_connections")
