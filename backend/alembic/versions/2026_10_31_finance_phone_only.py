"""Remove the deferred Gmail capture connection (#333).

v1 is phone-only: email reading is deferred, so the unused mail-connection table
is dropped. The evidence pipeline, source records, review candidates and the
import-cursor seam stay because phone capture uses them. Reversible: the
downgrade recreates the original table exactly, so a rollback can be replayed
against a deployment that still had Gmail connections.

Revision ID: 2026_10_31_finance_phone_only
Revises: 2026_10_31_finance_capture
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_31_finance_phone_only"
down_revision: str | Sequence[str] | None = "2026_10_31_finance_capture"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _mail_connection_table() -> None:
    op.create_table(
        "finance_mail_connections",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("refresh_token_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("scopes", sa.String(length=500), nullable=False),
        sa.Column(
            "label",
            sa.String(length=120),
            server_default="Jarvis/Finance",
            nullable=False,
        ),
        sa.Column("status", sa.String(length=32), server_default="active", nullable=False),
        sa.Column(
            "connected_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("last_sync_error", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active', 'reauth_required', 'revoked')",
            name="ck_finance_mail_connections_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_finance_mail_connections_user_id"),
    )


def upgrade() -> None:
    # Guarded because this is a tombstone on a branch that may already have run
    # a scratch downgrade/upgrade cycle.
    inspector = sa.inspect(op.get_bind())
    if "finance_mail_connections" in inspector.get_table_names():
        op.drop_table("finance_mail_connections")


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "finance_mail_connections" not in inspector.get_table_names():
        _mail_connection_table()
