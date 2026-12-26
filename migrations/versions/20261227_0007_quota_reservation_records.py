"""quota reservation records

Revision ID: 20261227_0007
Revises: 20261227_0006
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261227_0007"
down_revision: Union[str, Sequence[str], None] = "20261227_0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "quota_reservations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("usage_date", sa.String(length=10), nullable=False),
        sa.Column("usage_month", sa.String(length=7), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_quota_reservations_organization_id", "quota_reservations", ["organization_id"])
    op.create_index(
        "ix_quota_reservation_status_expires",
        "quota_reservations",
        ["status", "expires_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_quota_reservation_status_expires", table_name="quota_reservations")
    op.drop_index("ix_quota_reservations_organization_id", table_name="quota_reservations")
    op.drop_table("quota_reservations")
