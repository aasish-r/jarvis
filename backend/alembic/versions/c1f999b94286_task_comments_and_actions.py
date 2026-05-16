"""task comments and actions

Revision ID: c1f999b94286
Revises: ec71bba3de08
Create Date: 2026-05-16 17:32:52.261331

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c1f999b94286'
down_revision: Union[str, Sequence[str], None] = 'ec71bba3de08'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'task_comments',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('task_id', sa.String(length=36), nullable=False),
        sa.Column('body', sa.Text(), nullable=True),
        sa.Column('source', sa.String(length=32), nullable=False),
        sa.Column('source_message_id', sa.String(length=64), nullable=True),
        sa.Column('ai_confidence', sa.Float(), nullable=True),
        sa.Column(
            'created_at',
            sa.DateTime(),
            server_default=sa.text('(CURRENT_TIMESTAMP)'),
            nullable=False,
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(),
            server_default=sa.text('(CURRENT_TIMESTAMP)'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(['task_id'], ['tasks.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_task_comments_task_id'), 'task_comments', ['task_id'], unique=False
    )
    op.create_index(
        op.f('ix_task_comments_user_id'), 'task_comments', ['user_id'], unique=False
    )

    op.create_table(
        'comment_attachments',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('comment_id', sa.String(length=36), nullable=True),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('gcs_object', sa.String(length=512), nullable=False),
        sa.Column('mime_type', sa.String(length=128), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=True),
        sa.Column('width', sa.Integer(), nullable=True),
        sa.Column('height', sa.Integer(), nullable=True),
        sa.Column('uploaded', sa.Boolean(), nullable=False),
        sa.Column(
            'created_at',
            sa.DateTime(),
            server_default=sa.text('(CURRENT_TIMESTAMP)'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ['comment_id'], ['task_comments.id'], ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_comment_attachments_comment_id'),
        'comment_attachments',
        ['comment_id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_comment_attachments_user_id'),
        'comment_attachments',
        ['user_id'],
        unique=False,
    )

    op.create_table(
        'task_outbound_messages',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('chat_id', sa.String(length=64), nullable=False),
        sa.Column('message_id', sa.Integer(), nullable=False),
        sa.Column('task_id', sa.String(length=36), nullable=False),
        sa.Column(
            'created_at',
            sa.DateTime(),
            server_default=sa.text('(CURRENT_TIMESTAMP)'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(['task_id'], ['tasks.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_task_outbound_messages_chat_id'),
        'task_outbound_messages',
        ['chat_id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_task_outbound_messages_task_id'),
        'task_outbound_messages',
        ['task_id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_task_outbound_messages_user_id'),
        'task_outbound_messages',
        ['user_id'],
        unique=False,
    )

    op.create_table(
        'pending_telegram_actions',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('staged_attachment_ids', sa.JSON(), nullable=False),
        sa.Column('chat_id', sa.String(length=64), nullable=False),
        sa.Column('telegram_message_id', sa.Integer(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column(
            'created_at',
            sa.DateTime(),
            server_default=sa.text('(CURRENT_TIMESTAMP)'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_pending_telegram_actions_user_id'),
        'pending_telegram_actions',
        ['user_id'],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        op.f('ix_pending_telegram_actions_user_id'), table_name='pending_telegram_actions'
    )
    op.drop_table('pending_telegram_actions')
    op.drop_index(
        op.f('ix_task_outbound_messages_user_id'), table_name='task_outbound_messages'
    )
    op.drop_index(
        op.f('ix_task_outbound_messages_task_id'), table_name='task_outbound_messages'
    )
    op.drop_index(
        op.f('ix_task_outbound_messages_chat_id'), table_name='task_outbound_messages'
    )
    op.drop_table('task_outbound_messages')
    op.drop_index(
        op.f('ix_comment_attachments_user_id'), table_name='comment_attachments'
    )
    op.drop_index(
        op.f('ix_comment_attachments_comment_id'), table_name='comment_attachments'
    )
    op.drop_table('comment_attachments')
    op.drop_index(op.f('ix_task_comments_user_id'), table_name='task_comments')
    op.drop_index(op.f('ix_task_comments_task_id'), table_name='task_comments')
    op.drop_table('task_comments')
