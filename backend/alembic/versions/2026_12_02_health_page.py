"""Health page (#555): Pin/Hide and tip state on settings; what a goal measures.

``user_settings.health_page`` holds the viewer's Health page arrangement and tip
history as JSON: ``{"profiles": {owner_id: {"pinned": [card keys], "hidden": [card
keys]}}, "tips": {tip key: ISO date last shown}}``. Cards themselves are never
stored (ADR-0061).

``goals.measure`` links a goal to the measure its progress is read from
(``weight | sleep | steps | workouts | kcal``). Backfill: each profile's primary
goal with a ``kg`` target is the weight goal the fitness dashboard already drew,
so it becomes ``weight``; nothing else is guessed.

Revision ID: 2026_12_02_health_page
Revises: 2026_12_01_fold_guidelines_learnings
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_12_02_health_page"
down_revision: str | Sequence[str] | None = "2026_12_01_fold_guidelines_learnings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("user_settings") as batch:
        batch.add_column(
            sa.Column("health_page", sa.JSON(), nullable=False, server_default=sa.text("'{}'"))
        )
    with op.batch_alter_table("goals") as batch:
        batch.add_column(sa.Column("measure", sa.String(length=20), nullable=True))
    op.execute(
        """
        UPDATE goals SET measure = 'weight'
        WHERE lower(trim(coalesce(target_unit, ''))) IN ('kg', 'kgs', 'kilograms')
          AND id IN (SELECT primary_goal_id FROM user_profiles WHERE primary_goal_id IS NOT NULL)
        """
    )


def downgrade() -> None:
    with op.batch_alter_table("goals") as batch:
        batch.drop_column("measure")
    with op.batch_alter_table("user_settings") as batch:
        batch.drop_column("health_page")
