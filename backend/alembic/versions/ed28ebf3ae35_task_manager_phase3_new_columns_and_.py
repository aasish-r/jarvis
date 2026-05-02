"""task manager phase3: new columns and task_events table

Revision ID: ed28ebf3ae35
Revises: ecb01529fbcf
Create Date: 2026-05-02 16:45:39.134291

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ed28ebf3ae35'
down_revision: Union[str, Sequence[str], None] = 'ecb01529fbcf'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('tasks', sa.Column('estimated_minutes', sa.Integer(), nullable=True))
    op.add_column('tasks', sa.Column('effort_level', sa.String(length=20), nullable=True))
    op.add_column('tasks', sa.Column('effort_category', sa.String(length=50), nullable=True))
    op.add_column('tasks', sa.Column('scheduled_date', sa.Date(), nullable=True))
    op.add_column('tasks', sa.Column('scheduled_time', sa.Time(), nullable=True))
    op.add_column('tasks', sa.Column('completed_at', sa.DateTime(), nullable=True))
    op.add_column('tasks', sa.Column('deferred_count', sa.Integer(), nullable=False, server_default='0'))

    op.create_table(
        'task_events',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('task_id', sa.String(length=36), sa.ForeignKey('tasks.id'), nullable=False),
        sa.Column('user_id', sa.String(length=36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('from_status', sa.String(length=50), nullable=False),
        sa.Column('to_status', sa.String(length=50), nullable=False),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('metadata', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('task_events')
    op.drop_column('tasks', 'deferred_count')
    op.drop_column('tasks', 'completed_at')
    op.drop_column('tasks', 'scheduled_time')
    op.drop_column('tasks', 'scheduled_date')
    op.drop_column('tasks', 'effort_category')
    op.drop_column('tasks', 'effort_level')
    op.drop_column('tasks', 'estimated_minutes')
