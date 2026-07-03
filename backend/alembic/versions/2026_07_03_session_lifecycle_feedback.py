"""session lifecycle and feedback

Revision ID: session_lifecycle_20260703
Revises: add_goal_id_to_time_blocks_20260703
Create Date: 2026-07-03
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "session_lifecycle_20260703"
down_revision: str | Sequence[str] | None = "add_goal_id_to_time_blocks_20260703"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("time_blocks") as batch_op:
        batch_op.create_check_constraint(
            "ck_time_blocks_status",
            "status IN ('planned', 'done', 'missed', 'cancelled')",
        )

    op.create_table(
        "session_feedback",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "time_block_id",
            sa.String(36),
            sa.ForeignKey("time_blocks.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("focus_rating", sa.Integer(), nullable=False),
        sa.Column("work_rating", sa.Integer(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("learning_id", sa.String(36), sa.ForeignKey("learnings.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("focus_rating BETWEEN 1 AND 5", name="ck_session_feedback_focus"),
        sa.CheckConstraint("work_rating BETWEEN 1 AND 5", name="ck_session_feedback_work"),
    )
    op.create_index("ix_session_feedback_user", "session_feedback", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_session_feedback_user", table_name="session_feedback")
    op.drop_table("session_feedback")

    with op.batch_alter_table("time_blocks") as batch_op:
        batch_op.drop_constraint("ck_time_blocks_status", type_="check")
