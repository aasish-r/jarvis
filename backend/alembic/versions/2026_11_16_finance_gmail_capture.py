"""Gmail evidence capture: connection table and source-record columns (#353).

Adds ``finance_gmail_connections`` (the separate finance Google grant plus its
sync position: history watermark and six-month backfill cursor) and extends the
immutable evidence row with the DKIM-authenticated signing domain, a parse
state the extraction pipeline (#354) consumes, and PDF attachment metadata.
Additive and reversible. Pre-existing evidence that already carries a parse
result is marked ``extracted``; the rest starts ``pending``.

Revision ID: 2026_11_16_finance_gmail_capture
Revises: 2026_10_31_finance_phone_only
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_16_finance_gmail_capture"
down_revision: str | Sequence[str] | None = "2026_10_31_finance_phone_only"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PARSE_STATE_CHECK = "parse_state IN ('pending', 'extracted', 'ignored', 'failed')"


def upgrade() -> None:
    op.create_table(
        "finance_gmail_connections",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("refresh_token_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("scopes", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="active", nullable=False),
        sa.Column(
            "connected_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("last_sync_error", sa.String(length=255), nullable=True),
        sa.Column("history_id", sa.String(length=64), nullable=True),
        sa.Column("history_synced_at", sa.DateTime(), nullable=True),
        sa.Column("rescan_from", sa.Date(), nullable=True),
        sa.Column("fetch_retries", sa.Text(), nullable=True),
        sa.Column("backfill_state", sa.String(length=16), server_default="running", nullable=False),
        sa.Column("backfill_window_start", sa.Date(), nullable=True),
        sa.Column("backfill_page_token", sa.String(length=512), nullable=True),
        sa.Column("backfill_imported", sa.Integer(), server_default="0", nullable=False),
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
            "status IN ('active', 'reauth_required')",
            name="ck_finance_gmail_connections_status",
        ),
        sa.CheckConstraint(
            "backfill_state IN ('idle', 'running', 'done')",
            name="ck_finance_gmail_connections_backfill_state",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_finance_gmail_connections_user_id"),
    )

    with op.batch_alter_table("finance_source_records") as batch:
        batch.add_column(sa.Column("dkim_domain", sa.String(length=255), nullable=True))
        batch.add_column(
            sa.Column("parse_state", sa.String(length=16), server_default="pending", nullable=False)
        )
        batch.add_column(sa.Column("attachments_json", sa.Text(), nullable=True))
        batch.create_check_constraint("ck_finance_source_records_parse_state", PARSE_STATE_CHECK)

    op.execute("UPDATE finance_source_records SET parse_state = 'extracted' WHERE parsed_at IS NOT NULL")


def downgrade() -> None:
    with op.batch_alter_table("finance_source_records") as batch:
        batch.drop_constraint("ck_finance_source_records_parse_state", type_="check")
        batch.drop_column("attachments_json")
        batch.drop_column("parse_state")
        batch.drop_column("dkim_domain")

    op.drop_table("finance_gmail_connections")
