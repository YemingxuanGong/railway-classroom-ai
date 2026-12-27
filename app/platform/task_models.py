"""教师研学任务单、固定内容快照和匿名打开计数模型。"""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint, event, inspect, select
from sqlalchemy.orm import Mapped, mapped_column

from app.platform.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def generate_activity_code() -> str:
    return secrets.token_urlsafe(18)


class TaskSheetImmutableError(RuntimeError):
    """已发布任务版本及其题目快照不可修改。"""


class TaskSheet(Base):
    __tablename__ = "task_sheets"
    __table_args__ = (
        UniqueConstraint("activity_code", name="uq_task_sheet_activity_code"),
        UniqueConstraint("organization_id", "id", name="uq_task_sheet_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "id", "active_version_id"],
            [
                "task_sheet_versions.organization_id",
                "task_sheet_versions.task_sheet_id",
                "task_sheet_versions.id",
            ],
            name="fk_task_sheet_active_same_sheet_version",
            use_alter=True,
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    activity_code: Mapped[str] = mapped_column(String(64), default=generate_activity_code)
    state: Mapped[str] = mapped_column(String(20), default="draft")
    active_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class TaskSheetVersion(Base):
    __tablename__ = "task_sheet_versions"
    __table_args__ = (
        UniqueConstraint("task_sheet_id", "version_number", name="uq_task_version_sheet_number"),
        UniqueConstraint("organization_id", "id", name="uq_task_version_org_id"),
        UniqueConstraint("organization_id", "task_sheet_id", "id", name="uq_task_version_org_sheet_id"),
        ForeignKeyConstraint(
            ["organization_id", "task_sheet_id"],
            ["task_sheets.organization_id", "task_sheets.id"],
            name="fk_task_version_same_org_sheet",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    task_sheet_id: Mapped[str] = mapped_column(ForeignKey("task_sheets.id"), index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(20), default="draft")
    title: Mapped[str] = mapped_column(String(160))
    instructions: Mapped[str] = mapped_column(Text, default="")
    age_range: Mapped[str] = mapped_column(String(80), default="全年龄")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TaskSheetItem(Base):
    __tablename__ = "task_sheet_items"
    __table_args__ = (
        UniqueConstraint("task_version_id", "sort_order", name="uq_task_item_version_sort"),
        ForeignKeyConstraint(
            ["organization_id", "task_version_id"],
            ["task_sheet_versions.organization_id", "task_sheet_versions.id"],
            name="fk_task_item_same_org_version",
        ),
        ForeignKeyConstraint(
            ["organization_id", "exhibit_id", "content_version_id"],
            ["content_versions.organization_id", "content_versions.exhibit_id", "content_versions.id"],
            name="fk_task_item_fixed_published_content",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    task_version_id: Mapped[str] = mapped_column(ForeignKey("task_sheet_versions.id"), index=True)
    exhibit_id: Mapped[str] = mapped_column(ForeignKey("exhibits.id"), index=True)
    content_version_id: Mapped[str] = mapped_column(ForeignKey("content_versions.id"), index=True)
    sort_order: Mapped[int] = mapped_column(Integer)
    title_snapshot: Mapped[str] = mapped_column(String(200))
    task_text: Mapped[str] = mapped_column(Text)
    suggested_questions_json: Mapped[list] = mapped_column(JSON, default=list)
    source_snapshot_json: Mapped[list] = mapped_column(JSON, default=list)


class TaskOpenCounter(Base):
    __tablename__ = "task_open_counters"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "usage_date",
            "task_sheet_id",
            "task_version_id",
            name="uq_task_open_org_date_sheet_version",
        ),
        ForeignKeyConstraint(
            ["organization_id", "task_sheet_id"],
            ["task_sheets.organization_id", "task_sheets.id"],
            name="fk_task_open_same_org_sheet",
        ),
        ForeignKeyConstraint(
            ["organization_id", "task_sheet_id", "task_version_id"],
            [
                "task_sheet_versions.organization_id",
                "task_sheet_versions.task_sheet_id",
                "task_sheet_versions.id",
            ],
            name="fk_task_open_same_org_sheet_version",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    usage_date: Mapped[str] = mapped_column(String(10))
    task_sheet_id: Mapped[str] = mapped_column(ForeignKey("task_sheets.id"), index=True)
    task_version_id: Mapped[str] = mapped_column(ForeignKey("task_sheet_versions.id"), index=True)
    open_count: Mapped[int] = mapped_column(Integer, default=0)


@event.listens_for(TaskSheetVersion, "before_update")
def _block_published_task_version_update(mapper, connection, target: TaskSheetVersion) -> None:
    state_history = inspect(target).attrs.state.history
    old_state = state_history.deleted[0] if state_history.deleted else target.state
    if old_state in {"published", "superseded", "withdrawn"}:
        changed = {
            attribute.key
            for attribute in inspect(target).attrs
            if attribute.history.has_changes()
        }
        if changed == {"state"} and target.state in {"superseded", "withdrawn"}:
            return
        raise TaskSheetImmutableError("已发布任务版本不可修改")
    if target.state == "published":
        allowed = {"state", "published_at"}
        changed = {
            attribute.key
            for attribute in inspect(target).attrs
            if attribute.key not in allowed and attribute.history.has_changes()
        }
        if changed:
            raise TaskSheetImmutableError("发布任务版本时不可同时修改内容")


@event.listens_for(TaskSheetItem, "before_update")
@event.listens_for(TaskSheetItem, "before_delete")
def _block_task_item_mutation(mapper, connection, target: TaskSheetItem) -> None:
    raise TaskSheetImmutableError("任务题目快照不可修改")


@event.listens_for(TaskSheetItem, "before_insert")
def _block_insert_into_published_task_version(mapper, connection, target: TaskSheetItem) -> None:
    state = connection.execute(
        select(TaskSheetVersion.state).where(TaskSheetVersion.id == target.task_version_id)
    ).scalar_one_or_none()
    if state is not None and state != "draft":
        raise TaskSheetImmutableError("只有草稿任务版本可以增加题目")
