"""教师任务单管理和公开只读任务接口。"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.platform.db import get_session
from app.platform.dependencies import require_roles
from app.platform.models import ContentVersion, Exhibit
from app.platform.public_guards import check_public_request_rate, record_public_stat
from app.platform.qr_codes import build_qr_svg
from app.platform.task_models import TaskSheet, TaskSheetItem, TaskSheetVersion
from app.platform.task_schemas import (
    PublicTaskOut,
    PublishedTaskExhibitOut,
    StaffTaskSheetOut,
    TaskItemOut,
    TaskSheetInput,
    TaskSheetVersionOut,
    TaskSourceOut,
)
from app.platform.task_service import (
    TaskNotFound,
    TaskPermissionDenied,
    TaskStateError,
    TaskValidationError,
    create_task_sheet,
    get_public_task,
    increment_task_open,
    list_task_sheets,
    publish_task_sheet,
    revise_task_sheet,
    task_sheet_versions,
    withdraw_task_sheet,
)


staff_router = APIRouter(prefix="/api/staff/orgs/{slug}", tags=["staff-tasks"])
public_router = APIRouter(tags=["public-tasks"])
PUBLIC_DIR = Path(__file__).resolve().parents[2] / "public"


class TaskPublishInput(BaseModel):
    version_id: str | None = None


def _utc_iso(value: datetime | None) -> str | None:
    """SQLite 会丢弃时区信息；接口边界统一输出带 UTC 标记的 ISO 时间。"""

    if value is None:
        return None
    aware = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    return aware.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _published_questions(body_json: dict) -> list[str]:
    questions: list[str] = []
    for mode in ("teacher", "student", "public", "advanced"):
        for question in ((body_json or {}).get(mode) or {}).get("suggested_questions", []):
            normalized = str(question).strip()
            if normalized and normalized not in questions:
                questions.append(normalized)
    return questions[:10]


@public_router.get("/task/{activity_code}", include_in_schema=False)
def task_page(activity_code: str) -> FileResponse:
    return FileResponse(PUBLIC_DIR / "task.html")


@public_router.get("/task.html", include_in_schema=False)
def task_shell() -> FileResponse:
    """供 Service Worker 预缓存的可复用公开任务单外壳。"""

    return FileResponse(PUBLIC_DIR / "task.html")


@public_router.get("/task.css", include_in_schema=False)
def task_stylesheet() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "task.css", media_type="text/css")


@public_router.get("/task.js", include_in_schema=False)
def task_script() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "task.js", media_type="text/javascript")


@public_router.get("/task-ui.js", include_in_schema=False)
def task_ui_script() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "task-ui.js", media_type="text/javascript")


def _item_out(item: TaskSheetItem) -> TaskItemOut:
    return TaskItemOut(
        exhibit_id=item.exhibit_id,
        content_version_id=item.content_version_id,
        title=item.title_snapshot,
        task_text=item.task_text,
        suggested_questions=list(item.suggested_questions_json or []),
        sources=[TaskSourceOut(**source) for source in item.source_snapshot_json or []],
    )


def _version_out(db: Session, version: TaskSheetVersion) -> TaskSheetVersionOut:
    items = (
        db.query(TaskSheetItem)
        .filter_by(task_version_id=version.id, organization_id=version.organization_id)
        .order_by(TaskSheetItem.sort_order)
        .all()
    )
    return TaskSheetVersionOut(
        id=version.id,
        version_number=version.version_number,
        state=version.state,
        title=version.title,
        instructions=version.instructions,
        age_range=version.age_range,
        expires_at=_utc_iso(version.expires_at),
        published_at=_utc_iso(version.published_at),
        items=[_item_out(item) for item in items],
    )


def _sheet_out(db: Session, sheet) -> StaffTaskSheetOut:
    versions = (
        db.query(TaskSheetVersion)
        .filter_by(organization_id=sheet.organization_id, task_sheet_id=sheet.id)
        .order_by(TaskSheetVersion.version_number)
        .all()
    )
    return StaffTaskSheetOut(
        id=sheet.id,
        activity_code=sheet.activity_code,
        state=sheet.state,
        active_version_id=sheet.active_version_id,
        expires_at=_utc_iso(sheet.expires_at),
        versions=[_version_out(db, version) for version in versions],
    )


def _raise_http(exc: Exception) -> None:
    if isinstance(exc, (TaskNotFound, TaskPermissionDenied)):
        raise HTTPException(status_code=404, detail="任务单或展项不存在")
    if isinstance(exc, (TaskValidationError, TaskStateError)):
        raise HTTPException(status_code=409, detail=str(exc))
    raise exc


@staff_router.post("/task-sheets", response_model=StaffTaskSheetOut)
def create_sheet(
    payload: TaskSheetInput,
    context=Depends(require_roles("teacher", "owner")),
    db: Session = Depends(get_session),
):
    try:
        sheet = create_task_sheet(db, context.organization.id, context.user.id, payload)
    except Exception as exc:
        _raise_http(exc)
    return _sheet_out(db, sheet)


@staff_router.get("/published-exhibits", response_model=list[PublishedTaskExhibitOut])
def get_task_published_exhibits(
    context=Depends(require_roles("teacher", "owner")),
    db: Session = Depends(get_session),
):
    exhibits = (
        db.query(Exhibit)
        .filter(
            Exhibit.organization_id == context.organization.id,
            Exhibit.published_version_id.is_not(None),
        )
        .order_by(Exhibit.title)
        .all()
    )
    result = []
    for exhibit in exhibits:
        version = db.query(ContentVersion).filter_by(
            id=exhibit.published_version_id,
            organization_id=context.organization.id,
            exhibit_id=exhibit.id,
            state="published",
        ).one_or_none()
        if version is None:
            continue
        result.append(
            PublishedTaskExhibitOut(
                id=exhibit.id,
                slug=exhibit.slug,
                title=exhibit.title,
                content_version_id=version.id,
                suggested_questions=_published_questions(version.body_json),
            )
        )
    return result


@staff_router.get("/task-sheets", response_model=list[StaffTaskSheetOut])
def get_sheets(
    context=Depends(require_roles("teacher", "owner")),
    db: Session = Depends(get_session),
):
    try:
        sheets = list_task_sheets(db, context.organization.id, context.user.id)
    except Exception as exc:
        _raise_http(exc)
    return [_sheet_out(db, sheet) for sheet in sheets]


@staff_router.get("/task-sheets/{sheet_id}", response_model=StaffTaskSheetOut)
def get_sheet(
    sheet_id: str,
    context=Depends(require_roles("teacher", "owner")),
    db: Session = Depends(get_session),
):
    try:
        sheets = list_task_sheets(db, context.organization.id, context.user.id)
        sheet = next((item for item in sheets if item.id == sheet_id), None)
        if sheet is None:
            raise TaskNotFound("任务单不存在")
    except Exception as exc:
        _raise_http(exc)
    return _sheet_out(db, sheet)


@staff_router.post("/task-sheets/{sheet_id}/revisions", response_model=TaskSheetVersionOut)
def revise_sheet(
    sheet_id: str,
    payload: TaskSheetInput,
    context=Depends(require_roles("teacher", "owner")),
    db: Session = Depends(get_session),
):
    try:
        version = revise_task_sheet(db, context.organization.id, context.user.id, sheet_id, payload)
    except Exception as exc:
        _raise_http(exc)
    return _version_out(db, version)


@staff_router.post("/task-sheets/{sheet_id}/publish", response_model=TaskSheetVersionOut)
def publish_sheet(
    sheet_id: str,
    payload: TaskPublishInput,
    context=Depends(require_roles("teacher", "owner")),
    db: Session = Depends(get_session),
):
    try:
        version = publish_task_sheet(
            db, context.organization.id, context.user.id, sheet_id, payload.version_id
        )
    except Exception as exc:
        _raise_http(exc)
    return _version_out(db, version)


@staff_router.post("/task-sheets/{sheet_id}/withdraw", response_model=StaffTaskSheetOut)
def withdraw_sheet(
    sheet_id: str,
    context=Depends(require_roles("teacher", "owner")),
    db: Session = Depends(get_session),
):
    try:
        sheet = withdraw_task_sheet(db, context.organization.id, context.user.id, sheet_id)
    except Exception as exc:
        _raise_http(exc)
    return _sheet_out(db, sheet)


@staff_router.get("/task-sheets/{sheet_id}/qr.svg")
def task_sheet_qr_code(
    sheet_id: str,
    request: Request,
    context=Depends(require_roles("teacher", "owner")),
    db: Session = Depends(get_session),
) -> Response:
    sheet = db.query(TaskSheet).filter_by(
        id=sheet_id, organization_id=context.organization.id
    ).one_or_none()
    if sheet is None:
        raise HTTPException(status_code=404, detail="任务单不存在")
    try:
        get_public_task(db, sheet.activity_code)
    except TaskNotFound as exc:
        raise HTTPException(status_code=409, detail="任务单发布后才能生成二维码") from exc

    base_url = os.getenv("PUBLIC_BASE_URL") or str(request.base_url)
    target_url = f"{base_url.rstrip('/')}/task/{sheet.activity_code}"
    headers = {
        "Content-Disposition": f'attachment; filename="task-{sheet.activity_code}-qr.svg"',
        "Cache-Control": "private, no-store",
    }
    return Response(
        content=build_qr_svg(target_url), media_type="image/svg+xml", headers=headers
    )


@public_router.get("/api/public/tasks/{activity_code}", response_model=PublicTaskOut)
def public_task(
    activity_code: str,
    request: Request,
    db: Session = Depends(get_session),
):
    check_public_request_rate(request, db, "task_read")
    try:
        view = get_public_task(db, activity_code)
    except TaskNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    record_public_stat(db, lambda: increment_task_open(db, view))
    return PublicTaskOut(
        activity_code=view.sheet.activity_code,
        organization_name=view.organization.name,
        title=view.version.title,
        instructions=view.version.instructions,
        age_range=view.version.age_range,
        expires_at=_utc_iso(view.sheet.expires_at),
        version_number=view.version.version_number,
        items=[_item_out(item) for item in view.items],
    )
