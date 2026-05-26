"""align indexes and constraints with models

Revision ID: 25b6629b967b
Revises: 953e64db2b2c
Create Date: 2026-05-16 19:44:02.026779

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "25b6629b967b"
down_revision: str | Sequence[str] | None = "953e64db2b2c"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # food_items: rename indexes to match model declarations
    with op.batch_alter_table("food_items") as batch:
        batch.drop_index("ix_food_created_by")
        batch.drop_index("ix_food_name_norm")
        batch.create_index("ix_food_items_created_by", ["created_by"])
        batch.create_index("ix_food_items_name_normalized", ["name_normalized"])

    # nutrition_logs: drop orphaned index (no longer declared in model)
    with op.batch_alter_table("nutrition_logs") as batch:
        batch.drop_index("ix_nutrition_user_date")

    # physical_fitness_logs: drop orphaned indexes (no longer declared in model)
    with op.batch_alter_table("physical_fitness_logs") as batch:
        batch.drop_index("ix_fitness_milestones")
        batch.drop_index("ix_fitness_user_date")

    # weight_logs: drop orphaned indexes (no longer declared in model)
    with op.batch_alter_table("weight_logs") as batch:
        batch.drop_index("ix_weight_user_date")
        batch.drop_index("ix_weight_user_date_range")

    # task_events.created_at: align nullability with model (NOT NULL with server_default)
    with op.batch_alter_table("task_events") as batch:
        batch.alter_column(
            "created_at",
            existing_type=sa.DateTime(),
            nullable=False,
            existing_server_default=sa.text("CURRENT_TIMESTAMP"),
        )


def downgrade() -> None:
    """Downgrade schema."""
    # task_events.created_at: revert to nullable
    with op.batch_alter_table("task_events") as batch:
        batch.alter_column(
            "created_at",
            existing_type=sa.DateTime(),
            nullable=True,
            existing_server_default=sa.text("CURRENT_TIMESTAMP"),
        )

    # weight_logs: re-create old indexes
    with op.batch_alter_table("weight_logs") as batch:
        batch.create_index("ix_weight_user_date", ["user_id", "date"], unique=True)
        batch.create_index("ix_weight_user_date_range", ["user_id", "date"])

    # physical_fitness_logs: re-create old indexes
    with op.batch_alter_table("physical_fitness_logs") as batch:
        batch.create_index("ix_fitness_user_date", ["user_id", "date"])
        batch.create_index("ix_fitness_milestones", ["user_id", "date"])

    # nutrition_logs: re-create old index
    with op.batch_alter_table("nutrition_logs") as batch:
        batch.create_index("ix_nutrition_user_date", ["user_id", "date"])

    # food_items: revert index renames
    with op.batch_alter_table("food_items") as batch:
        batch.drop_index("ix_food_items_name_normalized")
        batch.drop_index("ix_food_items_created_by")
        batch.create_index("ix_food_name_norm", ["name_normalized"])
        batch.create_index("ix_food_created_by", ["created_by"])
