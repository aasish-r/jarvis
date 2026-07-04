"""Merge heads

Revision ID: 2cead41d6162
Revises: merge_focus_reality_heads_20260703, session_feedback_missed_reason_20260704
Create Date: 2026-07-04 15:54:59.200095

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2cead41d6162'  # pragma: allowlist secret
down_revision: Union[str, Sequence[str], None] = ('merge_focus_reality_heads_20260703', 'session_feedback_missed_reason_20260704')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
