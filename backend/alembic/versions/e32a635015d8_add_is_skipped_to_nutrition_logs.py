"""add is_skipped to nutrition_logs

Revision ID: e32a635015d8
Revises: 953e64db2b2c
Create Date: 2026-05-18 00:35:18.987120

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e32a635015d8'  # pragma: allowlist secret
down_revision: Union[str, Sequence[str], None] = '953e64db2b2c'  # pragma: allowlist secret
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("nutrition_logs") as batch:
        batch.add_column(
            sa.Column(
                "is_skipped",
                sa.Boolean(),
                server_default=sa.text("0"),
                nullable=False,
            )
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("nutrition_logs") as batch:
        batch.drop_column("is_skipped")
