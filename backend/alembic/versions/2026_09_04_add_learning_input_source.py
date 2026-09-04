"""add input source to learnings

Revision ID: 2026_09_04_add_learning_input_source
Revises: 2026_09_03_add_suggestion_confidence
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_09_04_add_learning_input_source"
down_revision: str | Sequence[str] | None = "2026_09_03_add_suggestion_confidence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("learnings") as batch_op:
        batch_op.add_column(sa.Column("input_source_id", sa.String(length=36), nullable=True))
        batch_op.create_foreign_key(
            "fk_learnings_input_source_id_input_sources",
            "input_sources",
            ["input_source_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("learnings") as batch_op:
        batch_op.drop_constraint(
            "fk_learnings_input_source_id_input_sources", type_="foreignkey"
        )
        batch_op.drop_column("input_source_id")
