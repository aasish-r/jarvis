"""Journal notes, hidden journal threads and journal prompts (#549, ADR-0059)

- ``journal_notes``: one row per thing Jarvis took from a journal entry, shown in
  the Journal margin (state done | needs_ok | undone | resolved | declined).
- ``conversations.journal_day``: marks a hidden per-day journal thread (status
  ``journal``), unique per user and day. ``uq_conversations_active_user`` is not
  touched, so a journal thread can never be the user's active Conversation.
- ``coaching_digest_items.source``: ``coach`` (every existing row) or
  ``journal``. The new ``accepted``/``retired`` statuses are plain strings in the
  existing ``status`` column and need no schema change.

Revision ID: 2026_11_28_journal_notes_and_threads
Revises: 2026_11_23_widen_card_statement_issuer
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_28_journal_notes_and_threads"
down_revision: str | Sequence[str] | None = "2026_11_23_widen_card_statement_issuer"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "journal_notes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column(
            "input_source_id",
            sa.String(36),
            sa.ForeignKey("input_sources.id"),
            nullable=False,
        ),
        sa.Column("source_line", sa.Text(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("label", sa.String(300), nullable=False),
        sa.Column("ref_type", sa.String(32), nullable=True),
        sa.Column("ref_id", sa.String(64), nullable=True),
        sa.Column(
            "assistant_action_id",
            sa.String(36),
            sa.ForeignKey("assistant_actions.id"),
            nullable=True,
        ),
        sa.Column("pending_action_id", sa.String(36), nullable=True),
        sa.Column("choices", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("chosen_choice_id", sa.String(64), nullable=True),
    )
    op.create_index("ix_journal_notes_user_date", "journal_notes", ["user_id", "entry_date"])

    with op.batch_alter_table("conversations") as batch:
        batch.add_column(sa.Column("journal_day", sa.Date(), nullable=True))
    op.create_index(
        "uq_conversations_journal_day",
        "conversations",
        ["user_id", "journal_day"],
        unique=True,
        sqlite_where=sa.text("journal_day IS NOT NULL"),
    )

    with op.batch_alter_table("coaching_digest_items") as batch:
        batch.add_column(
            sa.Column(
                "source",
                sa.String(16),
                nullable=False,
                server_default=sa.text("'coach'"),
            )
        )


def downgrade() -> None:
    # Journal prompts and their new statuses have no meaning before this
    # revision: drop journal-source rows, and fold accepted/retired coach rows
    # back into the old vocabulary (an accepted prompt was acted on, a retired one
    # was never answered).
    op.execute("DELETE FROM coaching_digest_items WHERE source = 'journal'")
    op.execute("UPDATE coaching_digest_items SET status = 'answered' WHERE status = 'accepted'")
    op.execute("UPDATE coaching_digest_items SET status = 'expired' WHERE status = 'retired'")
    with op.batch_alter_table("coaching_digest_items") as batch:
        batch.drop_column("source")

    # A hidden journal thread is kept (messages, actions and memories point at
    # it) but becomes an ordinary archived Conversation, which is never active.
    op.execute("UPDATE conversations SET status = 'archived' WHERE journal_day IS NOT NULL")
    op.drop_index("uq_conversations_journal_day", table_name="conversations")
    with op.batch_alter_table("conversations") as batch:
        batch.drop_column("journal_day")

    op.drop_index("ix_journal_notes_user_date", table_name="journal_notes")
    op.drop_table("journal_notes")
