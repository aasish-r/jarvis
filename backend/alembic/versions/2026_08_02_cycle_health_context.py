"""add explicit menstrual cycle boundaries

Revision ID: 2026_08_02_cycle_health_context
Revises: 2026_07_30_whole_health_open_issues
Create Date: 2026-08-02
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_08_02_cycle_health_context"
down_revision: str | Sequence[str] | None = "2026_07_30_whole_health_open_issues"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "menstrual_cycles",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "end_date IS NULL OR end_date >= start_date", name="ck_menstrual_cycles_range"
        ),
        sa.UniqueConstraint("user_id", "start_date", name="uq_menstrual_cycles_user_start"),
    )
    op.create_index("ix_menstrual_cycles_user_start", "menstrual_cycles", ["user_id", "start_date"])


def downgrade() -> None:
    op.drop_index("ix_menstrual_cycles_user_start", table_name="menstrual_cycles")
    op.drop_table("menstrual_cycles")
