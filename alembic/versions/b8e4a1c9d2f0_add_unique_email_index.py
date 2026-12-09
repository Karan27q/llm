"""Add unique index to users.email

Revision ID: b8e4a1c9d2f0
Revises: 0fcf75a3aa7f
Create Date: 2026-12-09 12:05:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b8e4a1c9d2f0'
down_revision: Union[str, Sequence[str], None] = '0fcf75a3aa7f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add unique index on users.email (allows multiple NULLs, blocks duplicate emails)."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_indexes = {idx['name'] for idx in inspector.get_indexes('users')}
    if 'ix_users_email' not in existing_indexes:
        op.create_index('ix_users_email', 'users', ['email'], unique=True)


def downgrade() -> None:
    """Drop unique index on users.email."""
    op.drop_index('ix_users_email', table_name='users')
