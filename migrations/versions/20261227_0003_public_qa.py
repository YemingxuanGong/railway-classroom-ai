"""public qa models

Revision ID: 20261227_0003
Revises: 20261226_0002
Create Date: 2026-12-27 01:27:18.574967

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '20261227_0003'
down_revision: Union[str, Sequence[str], None] = '20261226_0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_index('uq_exhibit_org_id', 'exhibits', ['organization_id', 'id'], unique=True)
    op.create_index('uq_content_version_org_id', 'content_versions', ['organization_id', 'id'], unique=True)
    op.create_index(
        'uq_content_version_org_exhibit_id',
        'content_versions',
        ['organization_id', 'exhibit_id', 'id'],
        unique=True,
    )

    op.create_table(
        'anonymous_throttles',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('key_hash', sa.String(length=64), nullable=False),
        sa.Column('window_start', sa.DateTime(timezone=True), nullable=False),
        sa.Column('count', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('key_hash', 'window_start', name='uq_anonymous_throttle_key_window'),
    )
    op.create_index(op.f('ix_anonymous_throttles_key_hash'), 'anonymous_throttles', ['key_hash'], unique=False)

    op.create_table(
        'answer_records',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('exhibit_id', sa.String(length=36), nullable=False),
        sa.Column('content_version_id', sa.String(length=36), nullable=False),
        sa.Column('mode', sa.String(length=20), nullable=False),
        sa.Column('retrieval_scope', sa.String(length=20), nullable=False),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('question_json', sa.JSON(), nullable=False),
        sa.Column('answer_json', sa.JSON(), nullable=False),
        sa.Column('evidence_json', sa.JSON(), nullable=False),
        sa.Column('model_id', sa.String(length=80), nullable=False),
        sa.Column('prompt_version', sa.String(length=40), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name='fk_answer_record_organization'),
        sa.ForeignKeyConstraint(['exhibit_id'], ['exhibits.id'], name='fk_answer_record_exhibit'),
        sa.ForeignKeyConstraint(['content_version_id'], ['content_versions.id'], name='fk_answer_record_version'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'exhibit_id'],
            ['exhibits.organization_id', 'exhibits.id'],
            name='fk_answer_record_same_org_exhibit',
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'content_version_id'],
            ['content_versions.organization_id', 'content_versions.id'],
            name='fk_answer_record_same_org_version',
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'exhibit_id', 'content_version_id'],
            [
                'content_versions.organization_id',
                'content_versions.exhibit_id',
                'content_versions.id',
            ],
            name='fk_answer_record_same_exhibit_version',
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('organization_id', 'id', name='uq_answer_record_org_id'),
        sa.UniqueConstraint(
            'organization_id',
            'exhibit_id',
            'content_version_id',
            'id',
            name='uq_answer_record_full_key',
        ),
    )
    op.create_index(op.f('ix_answer_records_content_version_id'), 'answer_records', ['content_version_id'], unique=False)
    op.create_index(op.f('ix_answer_records_exhibit_id'), 'answer_records', ['exhibit_id'], unique=False)
    op.create_index(op.f('ix_answer_records_organization_id'), 'answer_records', ['organization_id'], unique=False)

    op.create_table(
        'feedback',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('answer_id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('exhibit_id', sa.String(length=36), nullable=False),
        sa.Column('content_version_id', sa.String(length=36), nullable=False),
        sa.Column('feedback_type', sa.String(length=30), nullable=False),
        sa.Column('comment', sa.Text(), nullable=True),
        sa.Column('process_status', sa.String(length=20), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name='fk_feedback_organization'),
        sa.ForeignKeyConstraint(['exhibit_id'], ['exhibits.id'], name='fk_feedback_exhibit'),
        sa.ForeignKeyConstraint(['content_version_id'], ['content_versions.id'], name='fk_feedback_version'),
        sa.ForeignKeyConstraint(['answer_id'], ['answer_records.id'], name='fk_feedback_answer', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'exhibit_id'],
            ['exhibits.organization_id', 'exhibits.id'],
            name='fk_feedback_same_org_exhibit',
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'content_version_id'],
            ['content_versions.organization_id', 'content_versions.id'],
            name='fk_feedback_same_org_version',
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'answer_id'],
            ['answer_records.organization_id', 'answer_records.id'],
            name='fk_feedback_same_org_answer',
            ondelete='CASCADE',
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'exhibit_id', 'content_version_id', 'answer_id'],
            [
                'answer_records.organization_id',
                'answer_records.exhibit_id',
                'answer_records.content_version_id',
                'answer_records.id',
            ],
            name='fk_feedback_answer_full_key',
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_feedback_answer_id'), 'feedback', ['answer_id'], unique=False)
    op.create_index(op.f('ix_feedback_content_version_id'), 'feedback', ['content_version_id'], unique=False)
    op.create_index(op.f('ix_feedback_exhibit_id'), 'feedback', ['exhibit_id'], unique=False)
    op.create_index(op.f('ix_feedback_organization_id'), 'feedback', ['organization_id'], unique=False)

    op.create_table(
        'usage_counters',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('usage_date', sa.String(length=10), nullable=False),
        sa.Column('ai_calls', sa.Integer(), nullable=False),
        sa.Column('retrieval_calls', sa.Integer(), nullable=False),
        sa.Column('no_result_count', sa.Integer(), nullable=False),
        sa.Column('feedback_count', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name='fk_usage_counter_organization'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('organization_id', 'usage_date', name='uq_usage_org_date'),
    )
    op.create_index(op.f('ix_usage_counters_organization_id'), 'usage_counters', ['organization_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_usage_counters_organization_id'), table_name='usage_counters')
    op.drop_table('usage_counters')
    op.drop_index(op.f('ix_feedback_organization_id'), table_name='feedback')
    op.drop_index(op.f('ix_feedback_exhibit_id'), table_name='feedback')
    op.drop_index(op.f('ix_feedback_content_version_id'), table_name='feedback')
    op.drop_index(op.f('ix_feedback_answer_id'), table_name='feedback')
    op.drop_table('feedback')
    op.drop_index(op.f('ix_answer_records_organization_id'), table_name='answer_records')
    op.drop_index(op.f('ix_answer_records_exhibit_id'), table_name='answer_records')
    op.drop_index(op.f('ix_answer_records_content_version_id'), table_name='answer_records')
    op.drop_table('answer_records')
    op.drop_index(op.f('ix_anonymous_throttles_key_hash'), table_name='anonymous_throttles')
    op.drop_table('anonymous_throttles')
    op.drop_index('uq_content_version_org_exhibit_id', table_name='content_versions')
    op.drop_index('uq_content_version_org_id', table_name='content_versions')
    op.drop_index('uq_exhibit_org_id', table_name='exhibits')
