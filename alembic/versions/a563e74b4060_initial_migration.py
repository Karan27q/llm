"""Initial migration

Revision ID: a563e74b4060
Revises:
Create Date: 2026-06-18 16:27:32.198877

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a563e74b4060'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema in a PostgreSQL- and SQLite-compatible way."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if 'users' not in tables:
        op.create_table(
            'users',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('username', sa.String(length=150), nullable=False),
            sa.Column('password_hash', sa.String(length=256), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=True, server_default=sa.text('CURRENT_TIMESTAMP')),
            sa.Column('deleted_at', sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f('ix_users_created_at'), 'users', ['created_at'], unique=False)
        op.create_index(op.f('ix_users_username'), 'users', ['username'], unique=True)
    else:
        user_cols = {c['name'] for c in inspector.get_columns('users')}
        user_indexes = {idx['name'] for idx in inspector.get_indexes('users')}
        with op.batch_alter_table('users', schema=None) as batch_op:
            if 'deleted_at' not in user_cols:
                batch_op.add_column(sa.Column('deleted_at', sa.DateTime(), nullable=True))
            if op.f('ix_users_created_at') not in user_indexes:
                batch_op.create_index(op.f('ix_users_created_at'), ['created_at'], unique=False)
            if op.f('ix_users_username') not in user_indexes:
                batch_op.create_index(op.f('ix_users_username'), ['username'], unique=True)

    if 'conversations' not in tables:
        op.create_table(
            'conversations',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('title', sa.String(length=255), nullable=True),
            sa.Column('mode', sa.String(length=50), nullable=True, server_default='assistant'),
            sa.Column('created_at', sa.DateTime(), nullable=True, server_default=sa.text('CURRENT_TIMESTAMP')),
            sa.Column('updated_at', sa.DateTime(), nullable=True, server_default=sa.text('CURRENT_TIMESTAMP')),
            sa.Column('deleted_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f('ix_conversations_created_at'), 'conversations', ['created_at'], unique=False)
        op.create_index(op.f('ix_conversations_updated_at'), 'conversations', ['updated_at'], unique=False)
        op.create_index(op.f('ix_conversations_user_id'), 'conversations', ['user_id'], unique=False)
    else:
        conv_cols = {c['name'] for c in inspector.get_columns('conversations')}
        conv_indexes = {idx['name'] for idx in inspector.get_indexes('conversations')}
        with op.batch_alter_table('conversations', schema=None) as batch_op:
            if 'deleted_at' not in conv_cols:
                batch_op.add_column(sa.Column('deleted_at', sa.DateTime(), nullable=True))
            if op.f('ix_conversations_created_at') not in conv_indexes:
                batch_op.create_index(op.f('ix_conversations_created_at'), ['created_at'], unique=False)
            if op.f('ix_conversations_updated_at') not in conv_indexes:
                batch_op.create_index(op.f('ix_conversations_updated_at'), ['updated_at'], unique=False)
            if op.f('ix_conversations_user_id') not in conv_indexes:
                batch_op.create_index(op.f('ix_conversations_user_id'), ['user_id'], unique=False)

    if 'chat_messages' not in tables:
        op.create_table(
            'chat_messages',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('conversation_id', sa.Integer(), nullable=False),
            sa.Column('role', sa.String(length=50), nullable=False),
            sa.Column('content', sa.Text(), nullable=False),
            sa.Column('tokens', sa.Integer(), nullable=True, server_default='0'),
            sa.Column('timestamp', sa.DateTime(), nullable=True, server_default=sa.text('CURRENT_TIMESTAMP')),
            sa.Column('deleted_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f('ix_chat_messages_conversation_id'), 'chat_messages', ['conversation_id'], unique=False)
        op.create_index(op.f('ix_chat_messages_timestamp'), 'chat_messages', ['timestamp'], unique=False)
    else:
        msg_cols = {c['name'] for c in inspector.get_columns('chat_messages')}
        msg_indexes = {idx['name'] for idx in inspector.get_indexes('chat_messages')}
        with op.batch_alter_table('chat_messages', schema=None) as batch_op:
            if 'deleted_at' not in msg_cols:
                batch_op.add_column(sa.Column('deleted_at', sa.DateTime(), nullable=True))
            if 'session_id' in msg_cols:
                batch_op.drop_column('session_id')
            if op.f('ix_chat_messages_conversation_id') not in msg_indexes:
                batch_op.create_index(op.f('ix_chat_messages_conversation_id'), ['conversation_id'], unique=False)
            if op.f('ix_chat_messages_timestamp') not in msg_indexes:
                batch_op.create_index(op.f('ix_chat_messages_timestamp'), ['timestamp'], unique=False)

    if 'audit_logs' not in tables:
        op.create_table(
            'audit_logs',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=True),
            sa.Column('action', sa.String(length=100), nullable=False),
            sa.Column('ip_address', sa.String(length=50), nullable=True),
            sa.Column('details', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f('ix_audit_logs_action'), 'audit_logs', ['action'], unique=False)
        op.create_index(op.f('ix_audit_logs_created_at'), 'audit_logs', ['created_at'], unique=False)
        op.create_index(op.f('ix_audit_logs_user_id'), 'audit_logs', ['user_id'], unique=False)

    if 'sessions' in tables:
        op.drop_table('sessions')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_audit_logs_user_id'), table_name='audit_logs')
    op.drop_index(op.f('ix_audit_logs_created_at'), table_name='audit_logs')
    op.drop_index(op.f('ix_audit_logs_action'), table_name='audit_logs')
    op.drop_table('audit_logs')

    op.drop_index(op.f('ix_chat_messages_timestamp'), table_name='chat_messages')
    op.drop_index(op.f('ix_chat_messages_conversation_id'), table_name='chat_messages')
    op.drop_table('chat_messages')

    op.drop_index(op.f('ix_conversations_user_id'), table_name='conversations')
    op.drop_index(op.f('ix_conversations_updated_at'), table_name='conversations')
    op.drop_index(op.f('ix_conversations_created_at'), table_name='conversations')
    op.drop_table('conversations')

    op.drop_index(op.f('ix_users_username'), table_name='users')
    op.drop_index(op.f('ix_users_created_at'), table_name='users')
    op.drop_table('users')
