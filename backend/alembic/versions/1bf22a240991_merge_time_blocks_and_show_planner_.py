"""merge time_blocks and show_planner_setup heads

Revision ID: 1bf22a240991
Revises: time_blocks_2605, 36ea396680cc
Create Date: 2026-05-26 09:35:19.372990

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1bf22a240991'
down_revision: Union[str, Sequence[str], None] = ('time_blocks_2605', '36ea396680cc')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
