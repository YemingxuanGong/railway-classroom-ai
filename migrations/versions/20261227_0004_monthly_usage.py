"""monthly usage counters

Revision ID: 20261227_0004
Revises: 20261227_0003
Create Date: 2026-12-27 04:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '20261227_0004'
down_revision: Union[str, Sequence[str], None] = '20261227_0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'monthly_usage_counters',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('usage_month', sa.String(length=7), nullable=False),
        sa.Column('ai_calls', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('organization_id', 'usage_month', name='uq_monthly_usage_org_month'),
    )
    op.create_index(
        op.f('ix_monthly_usage_counters_organization_id'),
        'monthly_usage_counters',
        ['organization_id'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f('ix_monthly_usage_counters_organization_id'),
        table_name='monthly_usage_counters',
    )
    op.drop_table('monthly_usage_counters')
