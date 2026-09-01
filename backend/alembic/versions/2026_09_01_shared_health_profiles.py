"""add shared health profiles

Revision ID: 2026_09_01_shared_health_profiles
Revises: 2026_08_29_slot_notification_state
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_09_01_shared_health_profiles"
down_revision: str | Sequence[str] | None = "2026_08_29_slot_notification_state"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "health_profile_access",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("member_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("invited_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("accepted_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "role IN ('viewer', 'contributor', 'manager')", name="ck_health_profile_access_role"
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'active')", name="ck_health_profile_access_status"
        ),
        sa.UniqueConstraint(
            "owner_user_id", "member_user_id", name="uq_health_profile_access_member"
        ),
    )
    op.add_column(
        "health_occurrences", sa.Column("recorded_by_user_id", sa.String(36), nullable=True)
    )
    op.execute("UPDATE health_occurrences SET recorded_by_user_id = user_id")
    with op.batch_alter_table("health_occurrences") as batch:
        batch.alter_column("recorded_by_user_id", nullable=False)
        batch.create_foreign_key(
            "fk_health_occurrences_recorded_by_user_id_users",
            "users",
            ["recorded_by_user_id"],
            ["id"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    grant = bind.execute(
        sa.text("SELECT 1 FROM health_profile_access WHERE revoked_at IS NULL LIMIT 1")
    ).scalar()
    if grant:
        raise RuntimeError("Cannot downgrade: active or pending health access grants exist")
    contributed_occurrence = bind.execute(
        sa.text("SELECT 1 FROM health_occurrences WHERE recorded_by_user_id != user_id LIMIT 1")
    ).scalar()
    if contributed_occurrence:
        raise RuntimeError("Cannot downgrade: collaborator-authored health occurrences exist")
    with op.batch_alter_table("health_occurrences") as batch:
        batch.drop_constraint("fk_health_occurrences_recorded_by_user_id_users", type_="foreignkey")
        batch.drop_column("recorded_by_user_id")
    op.drop_table("health_profile_access")
