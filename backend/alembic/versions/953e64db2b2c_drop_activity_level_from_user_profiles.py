"""drop activity_level from user_profiles

Revision ID: 953e64db2b2c
Revises: 81210daf0705
Create Date: 2026-05-16 19:04:00.147722

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '953e64db2b2c'  # pragma: allowlist secret
down_revision: Union[str, Sequence[str], None] = '81210daf0705'  # pragma: allowlist secret
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Drop the activity_level column. SQLite-safe via batch_alter_table."""
    with op.batch_alter_table("user_profiles") as batch:
        batch.drop_column("activity_level")


def downgrade() -> None:
    """Re-add the column as nullable. Original values are not restored."""
    with op.batch_alter_table("user_profiles") as batch:
        batch.add_column(sa.Column("activity_level", sa.String(length=20), nullable=True))
