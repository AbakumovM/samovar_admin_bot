"""add torrent blocker tables

Revision ID: d4e7a1c9b2f3
Revises: c3f1d2a7b9e4
Create Date: 2026-11-28 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd4e7a1c9b2f3'
down_revision: Union[str, None] = 'c3f1d2a7b9e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'torrent_blocker_reports',
        sa.Column('report_id', sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column('user_uuid', sa.String(length=64), nullable=False),
        sa.Column('remnawave_user_id', sa.BigInteger(), nullable=False),
        sa.Column('username', sa.String(length=255), nullable=False),
        sa.Column('node_name', sa.String(length=64), nullable=False),
        sa.Column('ip', sa.String(length=64), nullable=False),
        sa.Column('destination', sa.String(length=255), nullable=False),
        sa.Column('network', sa.String(length=16), nullable=False),
        sa.Column('reported_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('report_id'),
    )
    op.create_index(
        'ix_torrent_blocker_reports_user_reported',
        'torrent_blocker_reports',
        ['user_uuid', 'reported_at'],
    )
    op.create_table(
        'torrent_blocker_alerts',
        sa.Column('user_uuid', sa.String(length=64), nullable=False),
        sa.Column('notified_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('user_uuid'),
    )


def downgrade() -> None:
    op.drop_table('torrent_blocker_alerts')
    op.drop_index('ix_torrent_blocker_reports_user_reported', table_name='torrent_blocker_reports')
    op.drop_table('torrent_blocker_reports')
