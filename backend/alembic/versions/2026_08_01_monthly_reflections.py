"""add monthly reflections

Revision ID: 2026_08_01_monthly_reflections
Revises: 6792522efb80
Create Date: 2026-08-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_08_01_monthly_reflections"  # pragma: allowlist secret
down_revision: str | Sequence[str] | None = "6792522efb80"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "monthly_reflections",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("month_start", sa.Date(), nullable=False),
        sa.Column("narrative", sa.Text(), nullable=False),
        sa.Column("reflection_question", sa.Text(), nullable=False),
        sa.Column("push_level_used", sa.Integer(), nullable=False),
        sa.Column("generated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "month_start", name="uq_user_monthly_reflection"),
    )


def downgrade() -> None:
    op.drop_table("monthly_reflections")
