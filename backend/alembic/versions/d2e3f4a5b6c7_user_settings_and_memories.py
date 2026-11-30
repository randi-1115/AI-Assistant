"""user_settings and user_memories

Revision ID: d2e3f4a5b6c7
Revises: c1d2e3f4a5b6
Create Date: 2026-11-28 00:00:00.000000

Keep this file ASCII-only to avoid cp936 decoding issues on this host.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = 'd2e3f4a5b6c7'
down_revision: Union[str, None] = 'c1d2e3f4a5b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'user_settings',
        sa.Column('user_id', mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column(
            'memory_enabled',
            sa.Boolean(),
            server_default=sa.text('1'),
            nullable=False,
        ),
        sa.Column('memory_last_extracted_message_id', mysql.BIGINT(unsigned=True), nullable=True),
        sa.Column('memory_last_extracted_at', mysql.DATETIME(fsp=3), nullable=True),
        sa.Column('settings_json', mysql.JSON(), nullable=True),
        sa.Column(
            'created_at',
            mysql.DATETIME(fsp=3),
            server_default=sa.text('CURRENT_TIMESTAMP(3)'),
            nullable=False,
        ),
        sa.Column(
            'updated_at',
            mysql.DATETIME(fsp=3),
            server_default=sa.text('CURRENT_TIMESTAMP(3)'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ['user_id'],
            ['users.id'],
            name=op.f('fk_user_settings_user_id_users'),
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('user_id', name=op.f('pk_user_settings')),
    )

    op.create_table(
        'user_memories',
        sa.Column('id', mysql.BIGINT(unsigned=True), autoincrement=True, nullable=False),
        sa.Column('user_id', mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column('content', sa.String(length=500), nullable=False),
        sa.Column('content_hash', mysql.CHAR(length=64), nullable=False),
        sa.Column(
            'category',
            sa.String(length=50),
            server_default='other',
            nullable=False,
        ),
        sa.Column(
            'importance',
            sa.Numeric(precision=3, scale=2),
            server_default=sa.text('0.50'),
            nullable=False,
        ),
        sa.Column('source_conversation_id', mysql.BIGINT(unsigned=True), nullable=True),
        sa.Column(
            'is_active',
            sa.Boolean(),
            server_default=sa.text('1'),
            nullable=False,
        ),
        sa.Column('last_used_at', mysql.DATETIME(fsp=3), nullable=True),
        sa.Column(
            'created_at',
            mysql.DATETIME(fsp=3),
            server_default=sa.text('CURRENT_TIMESTAMP(3)'),
            nullable=False,
        ),
        sa.Column(
            'updated_at',
            mysql.DATETIME(fsp=3),
            server_default=sa.text('CURRENT_TIMESTAMP(3)'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ['user_id'],
            ['users.id'],
            name=op.f('fk_user_memories_user_id_users'),
            ondelete='CASCADE',
        ),
        sa.ForeignKeyConstraint(
            ['source_conversation_id'],
            ['conversations.id'],
            name=op.f('fk_user_memories_source_conversation_id_conversations'),
            ondelete='SET NULL',
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_user_memories')),
        sa.UniqueConstraint(
            'user_id',
            'content_hash',
            name='uq_user_memories_user_content_hash',
        ),
    )
    op.create_index(
        'ix_user_memories_user_active_updated',
        'user_memories',
        ['user_id', 'is_active', 'updated_at'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index('ix_user_memories_user_active_updated', table_name='user_memories')
    op.drop_table('user_memories')
    op.drop_table('user_settings')
