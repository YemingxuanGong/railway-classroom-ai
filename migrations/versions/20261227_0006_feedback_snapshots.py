"""feedback snapshots

Revision ID: 20261227_0006
Revises: 20261227_0005
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261227_0006"
down_revision: Union[str, Sequence[str], None] = "20261227_0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("feedback", sa.Column("mode", sa.String(length=20), nullable=False, server_default="public"))
    op.add_column("feedback", sa.Column("retrieval_scope", sa.String(length=20), nullable=False, server_default="unavailable"))
    op.add_column("feedback", sa.Column("question_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
    op.add_column("feedback", sa.Column("answer_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
    op.add_column("feedback", sa.Column("evidence_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'")))
    op.add_column("feedback", sa.Column("model_id", sa.String(length=80), nullable=False, server_default=""))
    op.add_column("feedback", sa.Column("prompt_version", sa.String(length=40), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("feedback", "prompt_version")
    op.drop_column("feedback", "model_id")
    op.drop_column("feedback", "evidence_json")
    op.drop_column("feedback", "answer_json")
    op.drop_column("feedback", "question_json")
    op.drop_column("feedback", "retrieval_scope")
    op.drop_column("feedback", "mode")
