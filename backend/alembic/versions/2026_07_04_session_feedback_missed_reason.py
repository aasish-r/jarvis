"""add missed reason to session feedback

Revision ID: session_feedback_missed_reason_20260704
Revises: session_lifecycle_20260703
Create Date: 2026-07-04
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "session_feedback_missed_reason_20260704"
down_revision: str | Sequence[str] | None = "session_lifecycle_20260703"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("session_feedback") as batch_op:
        batch_op.add_column(sa.Column("missed_reason", sa.String(length=50), nullable=True))
        batch_op.alter_column("focus_rating", existing_type=sa.Integer(), nullable=True)
        batch_op.alter_column("work_rating", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table("session_feedback") as batch_op:
        batch_op.alter_column("focus_rating", existing_type=sa.Integer(), nullable=False)
        batch_op.alter_column("work_rating", existing_type=sa.Integer(), nullable=False)
        batch_op.drop_column("missed_reason")
