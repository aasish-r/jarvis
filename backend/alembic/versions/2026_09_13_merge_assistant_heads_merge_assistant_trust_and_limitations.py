"""merge assistant trust and limitations

Revision ID: 2026_09_13_merge_assistant_heads
Revises: 2026_09_13_assistant_trust, 2026_09_13_limitations
Create Date: 2026-09-11 16:07:14.287112

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2026_09_13_merge_assistant_heads'
down_revision: Union[str, Sequence[str], None] = ('2026_09_13_assistant_trust', '2026_09_13_limitations')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
