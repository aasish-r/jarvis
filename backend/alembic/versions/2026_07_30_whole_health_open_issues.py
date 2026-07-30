"""add health issue lifecycle state

Revision ID: 2026_07_30_whole_health_open_issues
Revises: 2026_07_25_deep_health_tracker
Create Date: 2026-07-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_07_30_whole_health_open_issues"
down_revision: str | Sequence[str] | None = "2026_07_25_deep_health_tracker"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("health_issues") as batch:
        batch.add_column(
            sa.Column("status", sa.String(16), nullable=False, server_default=sa.text("'open'"))
        )
        batch.add_column(sa.Column("resolved_at", sa.Date(), nullable=True))
        batch.create_check_constraint(
            "ck_health_issues_status", "status IN ('open', 'resolved')"
        )

    with op.batch_alter_table("visit_briefs", recreate="always") as batch:
        batch.drop_constraint("ck_visit_briefs_domain", type_="check")
        batch.create_check_constraint(
            "ck_visit_briefs_domain", "domain IN ('physical', 'mental', 'combined')"
        )


def downgrade() -> None:
    combined_brief = op.get_bind().execute(
        sa.text("SELECT 1 FROM visit_briefs WHERE domain = 'combined' LIMIT 1")
    ).scalar()
    if combined_brief:
        raise RuntimeError(
            "Cannot downgrade: combined Visit Briefs exist. Delete or migrate them before downgrading."
        )

    resolved_issue = op.get_bind().execute(
        sa.text(
            "SELECT 1 FROM health_issues "
            "WHERE status = 'resolved' OR resolved_at IS NOT NULL LIMIT 1"
        )
    ).scalar()
    if resolved_issue:
        raise RuntimeError(
            "Cannot downgrade: resolved health issues exist. Reopen them before downgrading."
        )

    with op.batch_alter_table("visit_briefs", recreate="always") as batch:
        batch.drop_constraint("ck_visit_briefs_domain", type_="check")
        batch.create_check_constraint(
            "ck_visit_briefs_domain", "domain IN ('physical', 'mental')"
        )

    with op.batch_alter_table("health_issues") as batch:
        batch.drop_constraint("ck_health_issues_status", type_="check")
        batch.drop_column("resolved_at")
        batch.drop_column("status")
