"""add password_changed_at to users

Revision ID: fec92e3d3d66
Revises: wb_android_2605
Create Date: 2026-05-25 14:28:35.852881

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'fec92e3d3d66'
down_revision: Union[str, Sequence[str], None] = 'wb_android_2605'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('password_changed_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'password_changed_at')
