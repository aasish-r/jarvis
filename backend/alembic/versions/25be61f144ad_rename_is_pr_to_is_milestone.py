"""rename is_pr to is_milestone

Revision ID: 25be61f144ad
Revises: 3fe11387e317
Create Date: 2026-05-16 00:03:45.285913

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '25be61f144ad'  # pragma: allowlist secret
down_revision: Union[str, Sequence[str], None] = '3fe11387e317'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("physical_fitness_logs") as batch:
        batch.alter_column("is_pr", new_column_name="is_milestone")

    op.create_index(
        "ix_fitness_milestones",
        "physical_fitness_logs",
        ["user_id", sa.text("date DESC")],
        unique=False,
        sqlite_where=sa.text("is_milestone = 1 AND status = 'confirmed'"),
    )
    op.create_index(
        "ix_fitness_user_date",
        "physical_fitness_logs",
        ["user_id", "date"],
        unique=False,
        sqlite_where=sa.text("status = 'confirmed'"),
    )


def downgrade() -> None:
    op.drop_index("ix_fitness_user_date", table_name="physical_fitness_logs")
    op.drop_index("ix_fitness_milestones", table_name="physical_fitness_logs")
    with op.batch_alter_table("physical_fitness_logs") as batch:
        batch.alter_column("is_milestone", new_column_name="is_pr")
