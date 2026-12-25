"""add attachments.kind for image / generated assets

Revision ID: e3f4a5b6c7d8
Revises: d2e3f4a5b6c7
Create Date: 2026-12-05 00:00:00.000000

Keep this file ASCII-only to avoid cp936 decoding issues on this host.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'e3f4a5b6c7d8'
down_revision: Union[str, None] = 'd2e3f4a5b6c7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'attachments',
        sa.Column(
            'kind',
            sa.String(length=16),
            server_default='document',
            nullable=False,
        ),
    )
    op.create_index(
        'ix_attachments_user_kind_created',
        'attachments',
        ['user_id', 'kind', 'created_at'],
        unique=False,
    )
    # Backfill existing image uploads. Older code rejected images, but a row may
    # still exist from a previous experiment or manual import.
    op.execute(
        "UPDATE attachments SET kind = 'image' "
        "WHERE extension IN ('.png', '.jpg', '.jpeg', '.gif', '.webp')"
    )


def downgrade() -> None:
    op.drop_index('ix_attachments_user_kind_created', table_name='attachments')
    op.drop_column('attachments', 'kind')
