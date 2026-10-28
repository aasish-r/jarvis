"""add ai_llm_calls telemetry (#304, T5)

One row per model call made through the LLM seam, with the caller-set purpose,
model/provider, LiteLLM-reported token usage (NULL when absent, never guessed),
latency, step index and status. No prompt or response content: this is a metrics
table, not a transcript. ``user_id`` is nullable for system work; conversation
and message are nullable so background calls can still be recorded.

Rows are kept for 90 days and purged daily by the scheduler through the
core-owned retention seam (ADR-0025).

Revision ID: 2026_10_28_ai_llm_calls
Revises: 2026_10_28_journal_extraction_receipts
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_28_ai_llm_calls"
down_revision: str | Sequence[str] | None = "2026_10_28_journal_extraction_receipts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_llm_calls",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=True),
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
        sa.Column("message_id", sa.String(length=36), nullable=True),
        sa.Column("purpose", sa.String(length=50), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("step_index", sa.Integer(), nullable=True),
        sa.Column("tool_name", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("error_class", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"]),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("ai_llm_calls", schema=None) as batch_op:
        batch_op.create_index("ix_ai_llm_calls_conversation_id", ["conversation_id"], unique=False)
        batch_op.create_index("ix_ai_llm_calls_created_at", ["created_at"], unique=False)
        batch_op.create_index("ix_ai_llm_calls_message_id", ["message_id"], unique=False)
        batch_op.create_index("ix_ai_llm_calls_user_id", ["user_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("ai_llm_calls", schema=None) as batch_op:
        batch_op.drop_index("ix_ai_llm_calls_user_id")
        batch_op.drop_index("ix_ai_llm_calls_message_id")
        batch_op.drop_index("ix_ai_llm_calls_created_at")
        batch_op.drop_index("ix_ai_llm_calls_conversation_id")

    op.drop_table("ai_llm_calls")
