"""教师研学任务单的创建、发布、撤回与公开读取服务。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import and_, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.platform.models import AuditLog, ContentVersion, Exhibit, Membership, Organization, utcnow
from app.platform.task_models import (
    TaskOpenCounter,
    TaskSheet,
    TaskSheetItem,
    TaskSheetVersion,
)
from app.platform.task_schemas import TaskItemInput, TaskSheetInput


class TaskNotFound(LookupError):
    pass


class TaskPermissionDenied(ValueError):
    pass


class TaskValidationError(ValueError):
    pass


class TaskStateError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class PublicTaskView:
    organization: Organization
    sheet: TaskSheet
    version: TaskSheetVersion
    items: tuple[TaskSheetItem, ...]


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _utc_or_none(value: datetime | None) -> datetime | None:
    """在写库前统一为 UTC，避免 SQLite 丢弃偏移后把墙上时间误当成 UTC。"""

    if value is None:
        return None
    aware = _aware(value)
    return aware.astimezone(timezone.utc)


def _assert_task_role(db: Session, organization_id: str, user_id: str) -> None:
    membership = db.query(Membership).filter_by(
        organization_id=organization_id, user_id=user_id
    ).one_or_none()
    if membership is None or membership.role not in {"teacher", "owner"}:
        raise TaskPermissionDenied("只有教师或机构负责人可以管理任务单")


def _sheet_for_org(db: Session, organization_id: str, sheet_id: str) -> TaskSheet:
    sheet = db.query(TaskSheet).filter_by(
        id=sheet_id, organization_id=organization_id
    ).one_or_none()
    if sheet is None:
        raise TaskNotFound("任务单不存在")
    return sheet


def _next_version_number(db: Session, sheet_id: str) -> int:
    current = db.query(func.max(TaskSheetVersion.version_number)).filter_by(
        task_sheet_id=sheet_id
    ).scalar()
    return (current or 0) + 1


def _snapshot_item(
    db: Session,
    organization_id: str,
    item: TaskItemInput,
    sort_order: int,
) -> TaskSheetItem:
    exhibit = db.query(Exhibit).filter_by(
        id=item.exhibit_id, organization_id=organization_id
    ).one_or_none()
    if exhibit is None or exhibit.published_version_id is None:
        raise TaskValidationError("任务单只能选择本机构已发布展项")
    version = db.query(ContentVersion).filter_by(
        id=exhibit.published_version_id,
        organization_id=organization_id,
        exhibit_id=exhibit.id,
        state="published",
    ).one_or_none()
    if version is None:
        raise TaskValidationError("展项当前发布版本不可用")
    published_questions: list[str] = []
    for mode in ("teacher", "student", "public", "advanced"):
        for question in ((version.body_json or {}).get(mode) or {}).get(
            "suggested_questions", []
        ):
            normalized = str(question).strip()
            if normalized and normalized not in published_questions:
                published_questions.append(normalized)
    sources = [
        {
            "id": source.id,
            "title": source.title,
            "publisher": source.publisher,
            "url": source.url,
        }
        for source in version.sources
        if source.organization_id == organization_id and source.review_state == "approved"
    ]
    selected = [value.strip() for value in item.selected_questions if value.strip()][:10]
    if any(question not in published_questions[:10] for question in selected):
        raise TaskValidationError("推荐问题必须来自展项当前已发布版本")
    return TaskSheetItem(
        organization_id=organization_id,
        exhibit_id=exhibit.id,
        content_version_id=version.id,
        sort_order=sort_order,
        title_snapshot=exhibit.title,
        task_text=item.task_text,
        suggested_questions_json=selected,
        source_snapshot_json=sources,
    )


def _add_version(
    db: Session,
    sheet: TaskSheet,
    actor_id: str,
    payload: TaskSheetInput,
) -> TaskSheetVersion:
    version = TaskSheetVersion(
        organization_id=sheet.organization_id,
        task_sheet_id=sheet.id,
        version_number=_next_version_number(db, sheet.id),
        state="draft",
        title=payload.title,
        instructions=payload.instructions,
        age_range=payload.age_range,
        expires_at=_utc_or_none(payload.expires_at),
        created_by=actor_id,
    )
    db.add(version)
    db.flush()
    for sort_order, item_payload in enumerate(payload.items, start=1):
        item = _snapshot_item(db, sheet.organization_id, item_payload, sort_order)
        item.task_version_id = version.id
        db.add(item)
    return version


def _audit(db: Session, organization_id: str, actor_id: str, entity_type: str, entity_id: str, action: str, metadata: dict | None = None) -> None:
    db.add(AuditLog(organization_id=organization_id, actor_id=actor_id, entity_type=entity_type, entity_id=entity_id, action=action, metadata_json=metadata or {}))


def create_task_sheet(
    db: Session, organization_id: str, actor_id: str, payload: TaskSheetInput
) -> TaskSheet:
    _assert_task_role(db, organization_id, actor_id)
    sheet = TaskSheet(organization_id=organization_id, created_by=actor_id, state="draft")
    db.add(sheet)
    db.flush()
    version = _add_version(db, sheet, actor_id, payload)
    _audit(db, organization_id, actor_id, "task_sheet", sheet.id, "task_sheet.create", {"task_version_id": version.id})
    db.commit()
    db.refresh(sheet)
    return sheet


def revise_task_sheet(
    db: Session,
    organization_id: str,
    actor_id: str,
    sheet_id: str,
    payload: TaskSheetInput,
) -> TaskSheetVersion:
    _assert_task_role(db, organization_id, actor_id)
    sheet = _sheet_for_org(db, organization_id, sheet_id)
    version = _add_version(db, sheet, actor_id, payload)
    _audit(db, organization_id, actor_id, "task_sheet_version", version.id, "task_version.revise", {"task_sheet_id": sheet.id})
    db.commit()
    db.refresh(version)
    return version


def publish_task_sheet(
    db: Session,
    organization_id: str,
    actor_id: str,
    sheet_id: str,
    version_id: str | None = None,
) -> TaskSheetVersion:
    _assert_task_role(db, organization_id, actor_id)
    sheet = _sheet_for_org(db, organization_id, sheet_id)
    query = db.query(TaskSheetVersion).filter_by(
        organization_id=organization_id, task_sheet_id=sheet.id
    )
    version = (
        query.filter_by(id=version_id).one_or_none()
        if version_id
        else query.filter_by(state="draft")
        .order_by(TaskSheetVersion.version_number.desc())
        .first()
    )
    if version is None or version.state != "draft":
        raise TaskStateError("只能发布草稿任务版本")
    if version.expires_at is not None and _aware(version.expires_at) <= utcnow():
        raise TaskValidationError("已过期任务单不能发布")
    if not db.query(TaskSheetItem).filter_by(task_version_id=version.id).count():
        raise TaskValidationError("任务单至少需要一道题")
    if sheet.active_version_id:
        previous = db.get(TaskSheetVersion, sheet.active_version_id)
        if previous is not None and previous.state == "published":
            previous.state = "superseded"
    version.state = "published"
    version.published_at = utcnow()
    sheet.expires_at = version.expires_at
    sheet.active_version_id = version.id
    sheet.state = "active"
    _audit(db, organization_id, actor_id, "task_sheet_version", version.id, "task_version.publish", {"task_sheet_id": sheet.id})
    db.commit()
    db.refresh(version)
    return version


def withdraw_task_sheet(
    db: Session, organization_id: str, actor_id: str, sheet_id: str
) -> TaskSheet:
    _assert_task_role(db, organization_id, actor_id)
    sheet = _sheet_for_org(db, organization_id, sheet_id)
    if not sheet.active_version_id:
        raise TaskStateError("任务单尚未发布")
    version = db.get(TaskSheetVersion, sheet.active_version_id)
    if version is not None:
        version.state = "withdrawn"
        _audit(db, organization_id, actor_id, "task_sheet_version", version.id, "task_version.withdraw", {"task_sheet_id": sheet.id})
    sheet.active_version_id = None
    sheet.state = "withdrawn"
    db.commit()
    db.refresh(sheet)
    return sheet


def get_public_task(
    db: Session, activity_code: str, now: datetime | None = None
) -> PublicTaskView:
    current = now or utcnow()
    sheet = db.query(TaskSheet).filter_by(
        activity_code=activity_code, state="active"
    ).one_or_none()
    if sheet is None or sheet.active_version_id is None:
        raise TaskNotFound("任务单不存在、已撤回或已过期")
    version = db.query(TaskSheetVersion).filter_by(
        id=sheet.active_version_id,
        organization_id=sheet.organization_id,
        task_sheet_id=sheet.id,
        state="published",
    ).one_or_none()
    organization = db.get(Organization, sheet.organization_id)
    if version is None or organization is None:
        raise TaskNotFound("任务单不存在、已撤回或已过期")
    if version.expires_at is not None and _aware(version.expires_at) <= current:
        raise TaskNotFound("任务单不存在、已撤回或已过期")
    items = tuple(
        db.query(TaskSheetItem)
        .filter_by(task_version_id=version.id, organization_id=sheet.organization_id)
        .order_by(TaskSheetItem.sort_order)
        .all()
    )
    referenced_pairs = {
        (item.exhibit_id, item.content_version_id) for item in items
    }
    if not referenced_pairs:
        raise TaskNotFound("任务单不存在、已撤回或已过期")
    exhibit_ids = {exhibit_id for exhibit_id, _ in referenced_pairs}
    version_ids = {content_version_id for _, content_version_id in referenced_pairs}
    snapshot_pairs = set(
        db.query(Exhibit.id, ContentVersion.id)
        .join(
            ContentVersion,
            and_(
                ContentVersion.exhibit_id == Exhibit.id,
                ContentVersion.organization_id == Exhibit.organization_id,
            ),
        )
        .filter(
            Exhibit.organization_id == sheet.organization_id,
            ContentVersion.organization_id == sheet.organization_id,
            ContentVersion.state.in_(("published", "superseded")),
            Exhibit.id.in_(exhibit_ids),
            ContentVersion.id.in_(version_ids),
        )
        .all()
    )
    live_exhibit_ids = {
        row[0]
        for row in db.query(Exhibit.id)
        .join(
            ContentVersion,
            and_(
                ContentVersion.id == Exhibit.published_version_id,
                ContentVersion.organization_id == Exhibit.organization_id,
                ContentVersion.exhibit_id == Exhibit.id,
            ),
        )
        .filter(
            Exhibit.organization_id == sheet.organization_id,
            ContentVersion.organization_id == sheet.organization_id,
            ContentVersion.state == "published",
            Exhibit.id.in_(exhibit_ids),
        )
        .all()
    }
    if not referenced_pairs.issubset(snapshot_pairs) or not exhibit_ids.issubset(
        live_exhibit_ids
    ):
        raise TaskNotFound("任务单不存在、已撤回或已过期")
    return PublicTaskView(
        organization=organization, sheet=sheet, version=version, items=items
    )


def increment_task_open(
    db: Session, view: PublicTaskView, now: datetime | None = None
) -> None:
    usage_date = (now or utcnow()).date().isoformat()
    values = {
        "id": str(uuid4()),
        "organization_id": view.organization.id,
        "usage_date": usage_date,
        "task_sheet_id": view.sheet.id,
        "task_version_id": view.version.id,
        "open_count": 1,
    }
    dialect = db.get_bind().dialect.name
    insert = sqlite_insert if dialect == "sqlite" else pg_insert
    statement = insert(TaskOpenCounter).values(**values).on_conflict_do_update(
        index_elements=[
            "organization_id",
            "usage_date",
            "task_sheet_id",
            "task_version_id",
        ],
        set_={"open_count": TaskOpenCounter.open_count + 1},
    )
    db.execute(statement)


def list_task_sheets(
    db: Session, organization_id: str, actor_id: str
) -> list[TaskSheet]:
    _assert_task_role(db, organization_id, actor_id)
    return (
        db.query(TaskSheet)
        .filter_by(organization_id=organization_id)
        .order_by(TaskSheet.created_at.desc())
        .all()
    )


def task_sheet_versions(
    db: Session, organization_id: str, actor_id: str, sheet_id: str
) -> list[TaskSheetVersion]:
    _assert_task_role(db, organization_id, actor_id)
    _sheet_for_org(db, organization_id, sheet_id)
    return (
        db.query(TaskSheetVersion)
        .filter_by(organization_id=organization_id, task_sheet_id=sheet_id)
        .order_by(TaskSheetVersion.version_number)
        .all()
    )
