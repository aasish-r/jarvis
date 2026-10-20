"""persist device sleep evidence for sleep/wake inference

#194: the Android app (#175) uploads a retained snapshot of *derived* sleep
evidence — Health Connect sleep-session summaries, merged device activity spans,
and device-derived nightly windows with mandatory source + confidence — as
additive fields on the existing device-authenticated Health Connect sync. These
three additive tables store that snapshot so the server can infer sleep/wake
without re-reading the phone.

Only summaries and merged windows are stored: the payload never carries a
per-event transition stream, and no raw sensor data is uploaded. The server
keeps no separate inferred-window table — inference is deterministic over this
evidence at read time. Rows are replaced per category on sync and pruned after
14 days, so the unique keys below are per-identity guardrails rather than
upsert targets.

Revision ID: 2026_10_20_sleep_evidence
Revises: 2026_10_20_coaching_signal_state
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_10_20_sleep_evidence"
down_revision: str | Sequence[str] | None = "2026_10_20_coaching_signal_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sleep_evidence_sessions",
        sa.Column("source_id", sa.String(length=255), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("ended_at", sa.DateTime(), nullable=False),
        sa.Column("source_label", sa.String(length=255), nullable=True),
        sa.Column("stage_minutes", sa.JSON(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "source_id", name="uq_sleep_evidence_sessions_user_source"
        ),
    )
    op.create_index(
        "ix_sleep_evidence_sessions_user_ended",
        "sleep_evidence_sessions",
        ["user_id", "ended_at"],
        unique=False,
    )

    op.create_table(
        "sleep_activity_windows",
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("ended_at", sa.DateTime(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "started_at",
            "ended_at",
            "kind",
            name="uq_sleep_activity_windows_identity",
        ),
    )
    op.create_index(
        "ix_sleep_activity_windows_user_started",
        "sleep_activity_windows",
        ["user_id", "started_at"],
        unique=False,
    )

    op.create_table(
        "sleep_device_windows",
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("ended_at", sa.DateTime(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("confidence", sa.String(length=16), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "started_at",
            "ended_at",
            "source",
            name="uq_sleep_device_windows_identity",
        ),
    )
    op.create_index(
        "ix_sleep_device_windows_user_started",
        "sleep_device_windows",
        ["user_id", "started_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_sleep_device_windows_user_started", table_name="sleep_device_windows")
    op.drop_table("sleep_device_windows")
    op.drop_index("ix_sleep_activity_windows_user_started", table_name="sleep_activity_windows")
    op.drop_table("sleep_activity_windows")
    op.drop_index(
        "ix_sleep_evidence_sessions_user_ended", table_name="sleep_evidence_sessions"
    )
    op.drop_table("sleep_evidence_sessions")
