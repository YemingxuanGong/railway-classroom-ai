"""split no-result counts by retrieval and model evidence checks

Revision ID: 20261229_0011
Revises: 20261229_0010
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261229_0011"
down_revision: Union[str, Sequence[str], None] = "20261229_0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "usage_counters",
        sa.Column(
            "evidence_miss_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "usage_counters",
        sa.Column(
            "model_no_result_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )


def downgrade() -> None:
    op.drop_column("usage_counters", "model_no_result_count")
    op.drop_column("usage_counters", "evidence_miss_count")
