"""merge notifications and session lifecycle heads

Revision ID: merge_focus_reality_heads_20260703
Revises: notifications_foundation_20260703, session_lifecycle_20260703
Create Date: 2026-07-03
"""

from collections.abc import Sequence

revision: str = "merge_focus_reality_heads_20260703"
down_revision: tuple[str, str] | Sequence[str] | None = (
    "notifications_foundation_20260703",
    "session_lifecycle_20260703",
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    return None


def downgrade() -> None:
    return None
