"""add prepared_total_g and consumed_g to nutrition_logs

Revision ID: 04a1add_portion
Revises: a1b2c3d4e5f6
Create Date: 2026-05-20 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "04a1add_portion"  # pragma: allowlist secret
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"  # pragma: allowlist secret
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "nutrition_logs",
        sa.Column("prepared_total_g", sa.Float(), nullable=True),
    )
    op.add_column(
        "nutrition_logs",
        sa.Column("consumed_g", sa.Float(), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("nutrition_logs", "consumed_g")
    op.drop_column("nutrition_logs", "prepared_total_g")
