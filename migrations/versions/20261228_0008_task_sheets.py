"""teacher task sheets and anonymous task-open counters

Revision ID: 20261228_0008
Revises: 20261227_0007
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261228_0008"
down_revision: Union[str, Sequence[str], None] = "20261227_0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "task_sheets",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("created_by", sa.String(length=36), nullable=False),
        sa.Column("activity_code", sa.String(length=64), nullable=False),
        sa.Column("state", sa.String(length=20), nullable=False, server_default="draft"),
        sa.Column("active_version_id", sa.String(length=36), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("activity_code", name="uq_task_sheet_activity_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_task_sheet_org_id"),
    )
    op.create_index("ix_task_sheets_organization_id", "task_sheets", ["organization_id"])
    op.create_index("ix_task_sheets_created_by", "task_sheets", ["created_by"])

    op.create_table(
        "task_sheet_versions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("task_sheet_id", sa.String(length=36), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=20), nullable=False, server_default="draft"),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("age_range", sa.String(length=80), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["task_sheet_id"], ["task_sheets.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["organization_id", "task_sheet_id"],
            ["task_sheets.organization_id", "task_sheets.id"],
            name="fk_task_version_same_org_sheet",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("task_sheet_id", "version_number", name="uq_task_version_sheet_number"),
        sa.UniqueConstraint("organization_id", "id", name="uq_task_version_org_id"),
        sa.UniqueConstraint(
            "organization_id", "task_sheet_id", "id", name="uq_task_version_org_sheet_id"
        ),
    )
    op.create_index(
        "ix_task_sheet_versions_organization_id", "task_sheet_versions", ["organization_id"]
    )
    op.create_index(
        "ix_task_sheet_versions_task_sheet_id", "task_sheet_versions", ["task_sheet_id"]
    )
    op.create_index(
        "ix_task_sheet_versions_created_by", "task_sheet_versions", ["created_by"]
    )

    # SQLite accepts forward table references inline; PostgreSQL requires the
    # referenced task_sheet_versions table to exist first.
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("task_sheets", recreate="always") as batch_op:
            batch_op.create_foreign_key(
                "fk_task_sheet_active_same_sheet_version",
                "task_sheet_versions",
                ["organization_id", "id", "active_version_id"],
                ["organization_id", "task_sheet_id", "id"],
            )
    else:
        op.create_foreign_key(
            "fk_task_sheet_active_same_sheet_version",
            "task_sheets",
            "task_sheet_versions",
            ["organization_id", "id", "active_version_id"],
            ["organization_id", "task_sheet_id", "id"],
        )

    op.create_table(
        "task_sheet_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("task_version_id", sa.String(length=36), nullable=False),
        sa.Column("exhibit_id", sa.String(length=36), nullable=False),
        sa.Column("content_version_id", sa.String(length=36), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("title_snapshot", sa.String(length=200), nullable=False),
        sa.Column("task_text", sa.Text(), nullable=False),
        sa.Column("suggested_questions_json", sa.JSON(), nullable=False),
        sa.Column("source_snapshot_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["task_version_id"], ["task_sheet_versions.id"]),
        sa.ForeignKeyConstraint(["exhibit_id"], ["exhibits.id"]),
        sa.ForeignKeyConstraint(["content_version_id"], ["content_versions.id"]),
        sa.ForeignKeyConstraint(
            ["organization_id", "task_version_id"],
            ["task_sheet_versions.organization_id", "task_sheet_versions.id"],
            name="fk_task_item_same_org_version",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "exhibit_id", "content_version_id"],
            ["content_versions.organization_id", "content_versions.exhibit_id", "content_versions.id"],
            name="fk_task_item_fixed_published_content",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("task_version_id", "sort_order", name="uq_task_item_version_sort"),
    )
    op.create_index("ix_task_sheet_items_organization_id", "task_sheet_items", ["organization_id"])
    op.create_index(
        "ix_task_sheet_items_task_version_id", "task_sheet_items", ["task_version_id"]
    )
    op.create_index("ix_task_sheet_items_exhibit_id", "task_sheet_items", ["exhibit_id"])
    op.create_index(
        "ix_task_sheet_items_content_version_id", "task_sheet_items", ["content_version_id"]
    )

    op.create_table(
        "task_open_counters",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("usage_date", sa.String(length=10), nullable=False),
        sa.Column("task_sheet_id", sa.String(length=36), nullable=False),
        sa.Column("task_version_id", sa.String(length=36), nullable=False),
        sa.Column("open_count", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["task_sheet_id"], ["task_sheets.id"]),
        sa.ForeignKeyConstraint(["task_version_id"], ["task_sheet_versions.id"]),
        sa.ForeignKeyConstraint(
            ["organization_id", "task_sheet_id"],
            ["task_sheets.organization_id", "task_sheets.id"],
            name="fk_task_open_same_org_sheet",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "task_sheet_id", "task_version_id"],
            [
                "task_sheet_versions.organization_id",
                "task_sheet_versions.task_sheet_id",
                "task_sheet_versions.id",
            ],
            name="fk_task_open_same_org_sheet_version",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "usage_date",
            "task_sheet_id",
            "task_version_id",
            name="uq_task_open_org_date_sheet_version",
        ),
    )
    op.create_index(
        "ix_task_open_counters_organization_id", "task_open_counters", ["organization_id"]
    )
    op.create_index(
        "ix_task_open_counters_task_sheet_id", "task_open_counters", ["task_sheet_id"]
    )
    op.create_index(
        "ix_task_open_counters_task_version_id", "task_open_counters", ["task_version_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_task_open_counters_task_version_id", table_name="task_open_counters")
    op.drop_index("ix_task_open_counters_task_sheet_id", table_name="task_open_counters")
    op.drop_index("ix_task_open_counters_organization_id", table_name="task_open_counters")
    op.drop_table("task_open_counters")

    op.drop_index("ix_task_sheet_items_content_version_id", table_name="task_sheet_items")
    op.drop_index("ix_task_sheet_items_exhibit_id", table_name="task_sheet_items")
    op.drop_index("ix_task_sheet_items_task_version_id", table_name="task_sheet_items")
    op.drop_index("ix_task_sheet_items_organization_id", table_name="task_sheet_items")
    op.drop_table("task_sheet_items")

    op.drop_index("ix_task_sheet_versions_created_by", table_name="task_sheet_versions")
    op.drop_index("ix_task_sheet_versions_task_sheet_id", table_name="task_sheet_versions")
    op.drop_index("ix_task_sheet_versions_organization_id", table_name="task_sheet_versions")

    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("task_sheets", recreate="always") as batch_op:
            batch_op.drop_constraint(
                "fk_task_sheet_active_same_sheet_version", type_="foreignkey"
            )
    else:
        op.drop_constraint(
            "fk_task_sheet_active_same_sheet_version",
            "task_sheets",
            type_="foreignkey",
        )

    op.drop_table("task_sheet_versions")

    op.drop_index("ix_task_sheets_created_by", table_name="task_sheets")
    op.drop_index("ix_task_sheets_organization_id", table_name="task_sheets")
    op.drop_table("task_sheets")
