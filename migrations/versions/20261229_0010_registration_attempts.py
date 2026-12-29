"""teacher registration invite attempts

Revision ID: 20261229_0010
Revises: 20261228_0009
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261229_0010"
down_revision: Union[str, Sequence[str], None] = "20261228_0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "staff_registration_attempts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("email_hash", sa.String(length=64), nullable=False),
        sa.Column("client_hash", sa.String(length=64), nullable=False),
        sa.Column("succeeded", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_staff_registration_attempts_email_hash",
        "staff_registration_attempts",
        ["email_hash"],
    )
    op.create_index(
        "ix_staff_registration_attempts_client_hash",
        "staff_registration_attempts",
        ["client_hash"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_staff_registration_attempts_client_hash",
        table_name="staff_registration_attempts",
    )
    op.drop_index(
        "ix_staff_registration_attempts_email_hash",
        table_name="staff_registration_attempts",
    )
    op.drop_table("staff_registration_attempts")
