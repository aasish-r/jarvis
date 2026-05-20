"""wellbeing v1 schema — 5 tables for Digital Wellbeing Tracker

Revision ID: wellbeing_v1
Revises: sw_nullable_2605
Create Date: 2026-05-20

Creates:
  - wellbeing_devices            (linked extensions, bcrypt token hashes)
  - wellbeing_link_tokens        (one-time pairing codes)
  - wellbeing_events             (raw event stream)
  - wellbeing_daily_rollups      (per-day per-domain aggregates)
  - wellbeing_tracked_domains    (per-user allowlist + category)
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "wellbeing_v1"
down_revision: str | Sequence[str] | None = "sw_nullable_2605"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "wellbeing_devices",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("token_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("last_seen_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_wellbeing_devices_user_id"),
        "wellbeing_devices",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "wellbeing_link_tokens",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("code", sa.String(length=10), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("consumed_at", sa.DateTime(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_wellbeing_link_tokens_user_id"),
        "wellbeing_link_tokens",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_wellbeing_link_tokens_code"),
        "wellbeing_link_tokens",
        ["code"],
        unique=True,
    )

    op.create_table(
        "wellbeing_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("device_id", sa.String(length=36), nullable=False),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("domain", sa.String(length=255), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
        sa.Column(
            "ingested_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("data", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["device_id"], ["wellbeing_devices.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_wellbeing_events_user_occurred",
        "wellbeing_events",
        ["user_id", "occurred_at"],
        unique=False,
    )
    op.create_index(
        "ix_wellbeing_events_user_domain_occurred",
        "wellbeing_events",
        ["user_id", "domain", "occurred_at"],
        unique=False,
    )

    op.create_table(
        "wellbeing_daily_rollups",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("domain", sa.String(length=255), nullable=False),
        sa.Column("category", sa.String(length=50), nullable=False),
        sa.Column("opens_count", sa.Integer(), nullable=False),
        sa.Column("active_seconds", sa.Integer(), nullable=False),
        sa.Column("scroll_burst_count", sa.Integer(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(), nullable=True),
        sa.Column(
            "computed_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_wellbeing_daily_rollups_user_date_domain",
        "wellbeing_daily_rollups",
        ["user_id", "date", "domain"],
        unique=True,
    )

    op.create_table(
        "wellbeing_tracked_domains",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("domain", sa.String(length=255), nullable=False),
        sa.Column("category", sa.String(length=50), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("capture_titles", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_wellbeing_tracked_domains_user_id"),
        "wellbeing_tracked_domains",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_wellbeing_tracked_domains_user_domain",
        "wellbeing_tracked_domains",
        ["user_id", "domain"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_wellbeing_tracked_domains_user_domain",
        table_name="wellbeing_tracked_domains",
    )
    op.drop_index(
        op.f("ix_wellbeing_tracked_domains_user_id"),
        table_name="wellbeing_tracked_domains",
    )
    op.drop_table("wellbeing_tracked_domains")

    op.drop_index(
        "ix_wellbeing_daily_rollups_user_date_domain",
        table_name="wellbeing_daily_rollups",
    )
    op.drop_table("wellbeing_daily_rollups")

    op.drop_index(
        "ix_wellbeing_events_user_domain_occurred",
        table_name="wellbeing_events",
    )
    op.drop_index(
        "ix_wellbeing_events_user_occurred",
        table_name="wellbeing_events",
    )
    op.drop_table("wellbeing_events")

    op.drop_index(
        op.f("ix_wellbeing_link_tokens_code"),
        table_name="wellbeing_link_tokens",
    )
    op.drop_index(
        op.f("ix_wellbeing_link_tokens_user_id"),
        table_name="wellbeing_link_tokens",
    )
    op.drop_table("wellbeing_link_tokens")

    op.drop_index(
        op.f("ix_wellbeing_devices_user_id"),
        table_name="wellbeing_devices",
    )
    op.drop_table("wellbeing_devices")
