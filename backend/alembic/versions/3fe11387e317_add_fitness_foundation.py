"""add fitness foundation

Revision ID: 3fe11387e317
Revises: 17a195bdfa9f
Create Date: 2026-05-16 00:02:11.643495

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3fe11387e317'
down_revision: Union[str, Sequence[str], None] = '17a195bdfa9f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "weight_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("source_id", sa.String(36), sa.ForeignKey("input_sources.id"), nullable=True),
        sa.Column("date", sa.Date, nullable=False),
        sa.Column("weight_kg", sa.Float, nullable=False),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("status", sa.String(50), nullable=False, server_default="pending_review"),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_weight_user_date",
        "weight_logs",
        ["user_id", "date"],
        unique=True,
        sqlite_where=sa.text("status = 'confirmed'"),
    )
    op.create_index(
        "ix_weight_user_date_range", "weight_logs", ["user_id", "date"], unique=False
    )

    op.create_table(
        "user_profiles",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("sex_at_birth", sa.String(10), nullable=True),
        sa.Column("birth_year", sa.Integer, nullable=True),
        sa.Column("height_cm", sa.Float, nullable=True),
        sa.Column("activity_level", sa.String(20), nullable=True),
        sa.Column("primary_goal_id", sa.String(36), sa.ForeignKey("goals.id"), nullable=True),
        sa.Column("weekly_cheat_meals_limit", sa.Integer, nullable=False, server_default="2"),
        sa.Column("weekly_cheat_workouts_limit", sa.Integer, nullable=False, server_default="1"),
        sa.Column("updated_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "food_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("name_normalized", sa.String(200), nullable=False),
        sa.Column("aliases", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("serving_weight_g", sa.Float, nullable=False, server_default="100"),
        sa.Column("kcal_per_100g", sa.Float, nullable=False),
        sa.Column("protein_g_per_100g", sa.Float, nullable=True),
        sa.Column("carbs_g_per_100g", sa.Float, nullable=True),
        sa.Column("fat_g_per_100g", sa.Float, nullable=True),
        sa.Column("fiber_g_per_100g", sa.Float, nullable=True),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("source_ref", sa.String(100), nullable=True),
        sa.Column("confidence", sa.String(10), nullable=False, server_default="medium"),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_food_name_norm", "food_items", ["name_normalized"], unique=False)
    op.create_index("ix_food_created_by", "food_items", ["created_by"], unique=False)

    op.create_table(
        "meal_ingredients",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "nutrition_log_id",
            sa.String(36),
            sa.ForeignKey("nutrition_logs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("food_item_id", sa.String(36), sa.ForeignKey("food_items.id"), nullable=True),
        sa.Column("raw_text", sa.String(300), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("qty", sa.Float, nullable=False),
        sa.Column("unit", sa.String(20), nullable=False),
        sa.Column("grams_equivalent", sa.Float, nullable=False),
        sa.Column("kcal", sa.Float, nullable=False, server_default="0"),
        sa.Column("protein_g", sa.Float, nullable=False, server_default="0"),
        sa.Column("carbs_g", sa.Float, nullable=False, server_default="0"),
        sa.Column("fat_g", sa.Float, nullable=False, server_default="0"),
        sa.Column("fiber_g", sa.Float, nullable=True),
        sa.Column("confidence", sa.String(10), nullable=False, server_default="medium"),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("user_edited", sa.Boolean, nullable=False, server_default=sa.false()),
    )

    with op.batch_alter_table("nutrition_logs") as batch:
        batch.drop_column("calories")
        batch.add_column(sa.Column("meal_name", sa.String(200), nullable=True))
        batch.add_column(sa.Column("consumed_at_time", sa.Time, nullable=True))
        batch.add_column(sa.Column("total_kcal", sa.Float, nullable=True))
        batch.add_column(sa.Column("total_protein_g", sa.Float, nullable=True))
        batch.add_column(sa.Column("total_carbs_g", sa.Float, nullable=True))
        batch.add_column(sa.Column("total_fat_g", sa.Float, nullable=True))
        batch.add_column(sa.Column("total_fiber_g", sa.Float, nullable=True))

    op.create_index(
        "ix_nutrition_user_date",
        "nutrition_logs",
        ["user_id", "date"],
        unique=False,
        sqlite_where=sa.text("status = 'confirmed'"),
    )


def downgrade() -> None:
    op.drop_index("ix_nutrition_user_date", table_name="nutrition_logs")
    with op.batch_alter_table("nutrition_logs") as batch:
        batch.drop_column("total_fiber_g")
        batch.drop_column("total_fat_g")
        batch.drop_column("total_carbs_g")
        batch.drop_column("total_protein_g")
        batch.drop_column("total_kcal")
        batch.drop_column("consumed_at_time")
        batch.drop_column("meal_name")
        batch.add_column(sa.Column("calories", sa.Integer, nullable=True))

    op.drop_table("meal_ingredients")
    op.drop_index("ix_food_created_by", table_name="food_items")
    op.drop_index("ix_food_name_norm", table_name="food_items")
    op.drop_table("food_items")
    op.drop_table("user_profiles")
    op.drop_index("ix_weight_user_date_range", table_name="weight_logs")
    op.drop_index("ix_weight_user_date", table_name="weight_logs")
    op.drop_table("weight_logs")
