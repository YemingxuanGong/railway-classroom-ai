"""anonymous exhibit, mode and feedback type counters

Revision ID: 20261228_0009
Revises: 20261228_0008
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261228_0009"
down_revision: Union[str, Sequence[str], None] = "20261228_0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "exhibit_usage_counters",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("exhibit_id", sa.String(length=36), nullable=False),
        sa.Column("usage_date", sa.String(length=10), nullable=False),
        sa.Column("visits", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mode_public", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mode_student", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mode_advanced", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mode_teacher", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["exhibit_id"], ["exhibits.id"]),
        sa.ForeignKeyConstraint(
            ["organization_id", "exhibit_id"],
            ["exhibits.organization_id", "exhibits.id"],
            name="fk_exhibit_usage_same_org_exhibit",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "usage_date",
            "exhibit_id",
            name="uq_exhibit_usage_org_date_exhibit",
        ),
    )
    op.create_index(
        "ix_exhibit_usage_counters_organization_id",
        "exhibit_usage_counters",
        ["organization_id"],
    )
    op.create_index(
        "ix_exhibit_usage_counters_exhibit_id",
        "exhibit_usage_counters",
        ["exhibit_id"],
    )

    op.create_table(
        "feedback_type_daily_counters",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("usage_date", sa.String(length=10), nullable=False),
        sa.Column("feedback_type", sa.String(length=30), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "usage_date",
            "feedback_type",
            name="uq_feedback_type_daily_org_date_type",
        ),
    )
    op.create_index(
        "ix_feedback_type_daily_counters_organization_id",
        "feedback_type_daily_counters",
        ["organization_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_feedback_type_daily_counters_organization_id",
        table_name="feedback_type_daily_counters",
    )
    op.drop_table("feedback_type_daily_counters")

    op.drop_index(
        "ix_exhibit_usage_counters_exhibit_id",
        table_name="exhibit_usage_counters",
    )
    op.drop_index(
        "ix_exhibit_usage_counters_organization_id",
        table_name="exhibit_usage_counters",
    )
    op.drop_table("exhibit_usage_counters")
