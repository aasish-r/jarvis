"""add show_planner_setup to user_settings

Revision ID: 36ea396680cc
Revises: fec92e3d3d66
Create Date: 2026-05-25 20:27:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "36ea396680cc"
down_revision: Union[str, Sequence[str], None] = "fec92e3d3d66"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "user_settings",
        sa.Column("show_planner_setup", sa.Boolean(), nullable=False, server_default=sa.text("1")),
    )


def downgrade() -> None:
    op.drop_column("user_settings", "show_planner_setup")
