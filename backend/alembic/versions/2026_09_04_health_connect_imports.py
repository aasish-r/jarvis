"""Import Health Connect period and activity records.

Revision ID: 2026_09_04_health_connect_imports
Revises: 2026_09_04_add_learning_input_source
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_09_04_health_connect_imports"
down_revision: str | Sequence[str] | None = "2026_09_04_add_learning_input_source"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DELETE FROM menstrual_cycles")
    op.drop_table("menstrual_bleed_days")
    with op.batch_alter_table("menstrual_cycles") as batch:
        batch.drop_constraint("uq_menstrual_cycles_user_start", type_="unique")
        batch.drop_column("recorded_by_user_id")
        batch.add_column(sa.Column("source_kind", sa.String(length=32), nullable=False, server_default="health_connect"))
        batch.add_column(sa.Column("source_record_id", sa.String(length=255), nullable=False, server_default=""))
        batch.add_column(sa.Column("source_label", sa.String(length=255), nullable=True))
        batch.add_column(sa.Column("imported_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")))
        batch.create_check_constraint("ck_menstrual_cycles_source_kind", "source_kind = 'health_connect'")
        batch.create_unique_constraint("uq_menstrual_cycles_source", ["source_kind", "source_record_id"])
    with op.batch_alter_table("physical_fitness_logs") as batch:
        batch.add_column(sa.Column("source_kind", sa.String(length=32), nullable=True))
        batch.add_column(sa.Column("source_record_id", sa.String(length=255), nullable=True))
        batch.add_column(sa.Column("source_label", sa.String(length=255), nullable=True))
        batch.add_column(sa.Column("imported_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("started_at", sa.DateTime(), nullable=True))
        batch.create_unique_constraint("uq_fitness_logs_source", ["source_kind", "source_record_id"])
    op.create_table(
        "health_connect_syncs",
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("connected_at", sa.DateTime(), nullable=True),
        sa.Column("disconnected_at", sa.DateTime(), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("cursor", sa.String(length=255), nullable=True),
    )
    op.create_table(
        "health_connect_daily_activity",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("steps", sa.Integer(), nullable=False),
        sa.Column("source_label", sa.String(length=255), nullable=True),
        sa.Column("imported_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("user_id", "date", name="uq_health_connect_activity_user_date"),
    )


def downgrade() -> None:
    op.drop_table("health_connect_daily_activity")
    op.drop_table("health_connect_syncs")
