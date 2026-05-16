"""workout calories and drop body_weight

Revision ID: ec71bba3de08
Revises: 779f4e015617
Create Date: 2026-05-16 12:40:00.453832

"""
from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ec71bba3de08'  # pragma: allowlist secret
down_revision: Union[str, Sequence[str], None] = '779f4e015617'  # pragma: allowlist secret
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SEED_MET_VALUES = [
    ("running", 9.8), ("walking", 3.5), ("brisk walking", 4.3),
    ("cycling", 6.8), ("weightlifting", 3.5), ("strength training", 5.0),
    ("yoga", 2.5), ("swimming", 6.0), ("hiking", 6.0), ("rowing", 7.0),
    ("elliptical", 5.0), ("jump rope", 11.0), ("pushups", 3.8),
    ("pullups", 8.0), ("sit-ups", 4.5), ("squats", 5.0), ("burpees", 8.0),
    ("treadmill", 6.0), ("stationary bike", 6.8), ("stairmaster", 9.0),
    ("pilates", 3.0), ("crossfit", 8.0), ("hiit", 8.0), ("basketball", 6.5),
    ("soccer", 7.0), ("tennis", 7.3), ("badminton", 5.5), ("dancing", 4.8),
    ("boxing", 7.8), ("stretching", 2.3),
]


def upgrade() -> None:
    """Upgrade schema."""
    # 1. Create exercise_met_values table
    op.create_table(
        "exercise_met_values",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("exercise_key", sa.String(length=255), nullable=False),
        sa.Column("met", sa.Float(), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(),
                  server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(),
                  server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("exercise_key"),
    )

    # 2. Seed exercise MET values
    bind = op.get_bind()
    for key, met in SEED_MET_VALUES:
        bind.execute(
            sa.text(
                "INSERT INTO exercise_met_values (id, exercise_key, met, source) "
                "VALUES (:id, :key, :met, 'seed')"
            ),
            {"id": str(uuid.uuid4()), "key": key, "met": met},
        )

    # 3. Add calorie-related columns to physical_fitness_logs
    with op.batch_alter_table("physical_fitness_logs") as batch:
        batch.add_column(sa.Column("calories_burned", sa.Float(), nullable=True))
        batch.add_column(sa.Column("met_value", sa.Float(), nullable=True))
        batch.add_column(sa.Column("calorie_source", sa.String(length=20), nullable=True))

    # 4. Backfill weight_logs from body_weight_kg
    rows = bind.execute(sa.text(
        "SELECT user_id, date, body_weight_kg FROM physical_fitness_logs "
        "WHERE body_weight_kg IS NOT NULL"
    )).fetchall()
    for user_id, day, weight in rows:
        existing = bind.execute(sa.text(
            "SELECT 1 FROM weight_logs WHERE user_id = :uid AND date = :d "
            "AND status = 'confirmed' LIMIT 1"
        ), {"uid": user_id, "d": day}).first()
        if existing:
            continue
        bind.execute(sa.text(
            "INSERT INTO weight_logs (id, user_id, date, weight_kg, status) "
            "VALUES (:id, :uid, :d, :w, 'confirmed')"
        ), {"id": str(uuid.uuid4()), "uid": user_id, "d": day, "w": weight})

    # 5. Drop body_weight_kg column
    with op.batch_alter_table("physical_fitness_logs") as batch:
        batch.drop_column("body_weight_kg")


def downgrade() -> None:
    """Downgrade schema."""
    # Restore body_weight_kg column (data not restored, lossy downgrade)
    with op.batch_alter_table("physical_fitness_logs") as batch:
        batch.add_column(sa.Column("body_weight_kg", sa.Float(), nullable=True))
        batch.drop_column("calorie_source")
        batch.drop_column("met_value")
        batch.drop_column("calories_burned")

    # Drop exercise_met_values table
    op.drop_table("exercise_met_values")
