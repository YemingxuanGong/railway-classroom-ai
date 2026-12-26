"""staff login attempts

Revision ID: 20261226_0002
Revises: 20261226_0001
Create Date: 2026-12-26 22:30:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261226_0002"
down_revision: Union[str, Sequence[str], None] = "20261226_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "staff_login_attempts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("email_hash", sa.String(length=64), nullable=False),
        sa.Column("client_hash", sa.String(length=64), nullable=False),
        sa.Column("succeeded", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_staff_login_attempts_email_hash"),
        "staff_login_attempts",
        ["email_hash"],
        unique=False,
    )
    op.create_index(
        op.f("ix_staff_login_attempts_client_hash"),
        "staff_login_attempts",
        ["client_hash"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_staff_login_attempts_client_hash"), table_name="staff_login_attempts")
    op.drop_index(op.f("ix_staff_login_attempts_email_hash"), table_name="staff_login_attempts")
    op.drop_table("staff_login_attempts")
