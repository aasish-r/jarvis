"""add independent period access grants and period authors"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_09_02_period_access_grants"
down_revision: str | Sequence[str] | None = "2026_09_01_shared_health_profiles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("health_profile_access") as batch:
        batch.add_column(
            sa.Column("period_role", sa.String(16), nullable=False, server_default="none")
        )
        batch.create_check_constraint(
            "ck_health_profile_access_period_role",
            "period_role IN ('none', 'viewer', 'contributor', 'manager')",
        )

    for table in ("menstrual_cycles", "menstrual_bleed_days"):
        op.add_column(table, sa.Column("recorded_by_user_id", sa.String(36), nullable=True))
        op.execute(sa.text(f"UPDATE {table} SET recorded_by_user_id = user_id"))
        with op.batch_alter_table(table) as batch:
            batch.alter_column("recorded_by_user_id", nullable=False)
            batch.create_foreign_key(
                f"fk_{table}_recorded_by_user_id_users",
                "users",
                ["recorded_by_user_id"],
                ["id"],
            )


def downgrade() -> None:
    bind = op.get_bind()
    grant = bind.execute(
        sa.text(
            "SELECT 1 FROM health_profile_access "
            "WHERE revoked_at IS NULL AND period_role != 'none' LIMIT 1"
        )
    ).scalar()
    if grant:
        raise RuntimeError("Cannot downgrade: non-none period access grants exist")
    for table in ("menstrual_cycles", "menstrual_bleed_days"):
        authored = bind.execute(
            sa.text(f"SELECT 1 FROM {table} WHERE recorded_by_user_id != user_id LIMIT 1")
        ).scalar()
        if authored:
            raise RuntimeError(f"Cannot downgrade: collaborator-authored {table} exist")

    for table in ("menstrual_cycles", "menstrual_bleed_days"):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f"fk_{table}_recorded_by_user_id_users", type_="foreignkey")
            batch.drop_column("recorded_by_user_id")
    with op.batch_alter_table("health_profile_access") as batch:
        batch.drop_constraint("ck_health_profile_access_period_role", type_="check")
        batch.drop_column("period_role")
