"""platform monthly usage

Revision ID: 20261227_0005
Revises: 20261227_0004
Create Date: 2026-12-27 05:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '20261227_0005'
down_revision: Union[str, Sequence[str], None] = '20261227_0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'usage_counters',
        sa.Column('ai_quota_used', sa.Integer(), nullable=False, server_default='0'),
    )
    op.add_column(
        'monthly_usage_counters',
        sa.Column('ai_quota_used', sa.Integer(), nullable=False, server_default='0'),
    )
    op.create_table(
        'platform_monthly_usage',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('usage_month', sa.String(length=7), nullable=False),
        sa.Column('ai_calls', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('usage_month', name='uq_platform_monthly_usage_month'),
    )


def downgrade() -> None:
    op.drop_table('platform_monthly_usage')
    op.drop_column('monthly_usage_counters', 'ai_quota_used')
    op.drop_column('usage_counters', 'ai_quota_used')
