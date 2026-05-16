"""unique constraint on outbound message lookup

Revision ID: 81210daf0705
Revises: c1f999b94286
Create Date: 2026-05-16 18:17:58.395200

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '81210daf0705'  # pragma: allowlist secret
down_revision: Union[str, Sequence[str], None] = 'c1f999b94286'  # pragma: allowlist secret
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('task_outbound_messages') as batch_op:
        batch_op.create_unique_constraint(
            'uq_task_outbound_chat_message', ['chat_id', 'message_id']
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('task_outbound_messages') as batch_op:
        batch_op.drop_constraint('uq_task_outbound_chat_message', type_='unique')
