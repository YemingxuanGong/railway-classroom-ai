"""公开扫码页面、展项读取、安全问答与匿名反馈接口。"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import load_settings
from app.llm import ChatModel, create_model
from app.platform.db import get_session
from app.platform.feedback_service import FeedbackTargetNotFound, create_feedback
from app.platform.models import SourceRecord
from app.platform.public_qa import VisitorQuestion, answer_public_question
from app.platform.public_schemas import (
    PublicAskRequest,
    PublicAskResponse,
    PublicEvidence,
    PublicExhibitInfo,
    PublicExhibitResponse,
    PublicFeedbackRequest,
    PublicFeedbackResponse,
    PublicModeContent,
    PublicOrganization,
    PublicSource,
)
from app.platform.public_service import (
    PUBLIC_MODES,
    PublishedExhibitNotFound,
    get_published_exhibit,
)
from app.platform.quota import (
    IdentitySecretMissing,
    PublicIdentity,
    QuotaExceeded,
    check_public_rate,
    reserve_ai_call,
)
from app.platform.stats_service import increment_exhibit_visit, increment_mode_usage


PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
PUBLIC_DIR = PROJECT_ROOT / "public"
router = APIRouter()
logger = logging.getLogger(__name__)


class DatabaseQuotaGate:
    """把额度模块函数适配为公开问答编排器使用的依赖对象。"""

    def reserve_ai_call(self, db: Session, organization_id: str):
        return reserve_ai_call(db, organization_id)


@lru_cache(maxsize=1)
def get_public_model() -> ChatModel | None:
    """按环境配置延迟创建模型；公开页面没有模型时仍能展示审核内容。"""

    return create_model(load_settings())


def get_public_quota() -> DatabaseQuotaGate:
    return DatabaseQuotaGate()


def _public_sources(records) -> list[PublicSource]:
    return [
        PublicSource(
            id=source.id,
            title=source.title,
            publisher=source.publisher,
            url=source.url,
        )
        for source in records
    ]


def _check_rate(request: Request, db: Session, action: str) -> None:
    try:
        identity = PublicIdentity.from_request(request)
        check_public_rate(db, identity, action)
    except IdentitySecretMissing as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="公开访问保护尚未配置，请稍后重试。",
        ) from exc
    except QuotaExceeded as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="请求过于频繁，请稍后再试。",
        ) from exc


def _record_public_stat(db: Session, callback) -> None:
    """匿名计数失败时回滚统计事务，不阻断公开讲解与原文阅读。"""

    try:
        callback()
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.warning("匿名统计写入失败，已跳过本次计数：%s", type(exc).__name__)


def _sources_by_ids(db: Session, organization_id: str, source_ids) -> list[PublicSource]:
    ids = list(dict.fromkeys(source_ids))
    if not ids:
        return []
    records = (
        db.query(SourceRecord)
        .filter(
            SourceRecord.organization_id == organization_id,
            SourceRecord.id.in_(ids),
            SourceRecord.review_state == "approved",
        )
        .all()
    )
    by_id = {record.id: record for record in records}
    return _public_sources(by_id[source_id] for source_id in ids if source_id in by_id)


@router.get("/exhibit/{org_slug}/{exhibit_slug}", include_in_schema=False)
def exhibit_page(org_slug: str, exhibit_slug: str) -> FileResponse:
    return FileResponse(PUBLIC_DIR / "exhibit.html")


@router.get("/exhibit.html", include_in_schema=False)
def exhibit_shell() -> FileResponse:
    """供 Service Worker 预缓存的可复用公开讲解页面外壳。"""

    return FileResponse(PUBLIC_DIR / "exhibit.html")


@router.get("/exhibit.css", include_in_schema=False)
def exhibit_stylesheet() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "exhibit.css", media_type="text/css")


@router.get("/exhibit.js", include_in_schema=False)
def exhibit_script() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "exhibit.js", media_type="text/javascript")


@router.get("/exhibit-cache.js", include_in_schema=False)
def exhibit_cache_script() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "exhibit-cache.js", media_type="text/javascript")


@router.get("/offline-cache.js", include_in_schema=False)
def offline_cache_script() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "offline-cache.js", media_type="text/javascript")


@router.get("/sw.js", include_in_schema=False)
def service_worker_script() -> FileResponse:
    """Service Worker 必须位于根路径；禁止长期缓存以便及时更新。"""

    return FileResponse(
        PUBLIC_DIR / "sw.js",
        media_type="text/javascript",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


@router.get("/manifest.webmanifest", include_in_schema=False)
def web_app_manifest() -> FileResponse:
    return FileResponse(
        PUBLIC_DIR / "manifest.webmanifest",
        media_type="application/manifest+json",
    )


@router.get("/app-icon.svg", include_in_schema=False)
def web_app_icon() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "app-icon.svg", media_type="image/svg+xml")


@router.get(
    "/api/public/exhibits/{org_slug}/{exhibit_slug}",
    response_model=PublicExhibitResponse,
)
def read_public_exhibit(
    org_slug: str,
    exhibit_slug: str,
    request: Request,
    db: Session = Depends(get_session),
) -> PublicExhibitResponse:
    _check_rate(request, db, "retrieval")
    try:
        view = get_published_exhibit(db, org_slug, exhibit_slug)
    except PublishedExhibitNotFound as exc:
        raise HTTPException(status_code=404, detail="公开内容不存在") from exc

    _record_public_stat(
        db,
        lambda: increment_exhibit_visit(
            db, view.organization.id, view.exhibit.id
        ),
    )

    modes: dict[str, PublicModeContent] = {}
    for mode in PUBLIC_MODES:
        raw = view.modes.get(mode) or {}
        questions = raw.get("suggested_questions") or []
        modes[mode] = PublicModeContent(
            title=str(raw.get("title") or view.exhibit.title),
            body=str(raw.get("body") or ""),
            suggested_questions=[str(item) for item in questions if str(item).strip()],
        )
    return PublicExhibitResponse(
        organization=PublicOrganization(
            slug=view.organization.slug,
            name=view.organization.name,
        ),
        exhibit=PublicExhibitInfo(
            slug=view.exhibit.slug,
            title=view.exhibit.title,
            exhibition_title=view.exhibition.title,
            zone_title=view.zone.title,
        ),
        content_version=view.version.version_number,
        modes=modes,
        sources=_public_sources(view.sources),
    )


@router.post("/api/public/ask", response_model=PublicAskResponse)
def ask_public_exhibit(
    payload: PublicAskRequest,
    request: Request,
    db: Session = Depends(get_session),
    model: ChatModel | None = Depends(get_public_model),
    quota: DatabaseQuotaGate = Depends(get_public_quota),
) -> PublicAskResponse:
    try:
        published_view = get_published_exhibit(
            db, payload.org_slug, payload.exhibit_slug
        )
    except PublishedExhibitNotFound as exc:
        raise HTTPException(status_code=404, detail="展项不存在或尚未发布") from exc

    _check_rate(request, db, "retrieval")
    _record_public_stat(
        db,
        lambda: increment_mode_usage(
            db,
            published_view.organization.id,
            published_view.exhibit.id,
            payload.mode,
        ),
    )
    result = answer_public_question(
        db,
        VisitorQuestion(
            org_slug=payload.org_slug,
            exhibit_slug=payload.exhibit_slug,
            mode=payload.mode,
            question=payload.question,
        ),
        model,
        quota,
        anonymous_ai_gate=lambda: _check_rate(request, db, "ai"),
    )

    organization = published_view.organization

    evidence: list[PublicEvidence] = []
    for index, result_item in enumerate(result.evidence, start=1):
        sources = (
            _sources_by_ids(db, organization.id, result_item.passage.source_ids)
            if organization is not None
            else []
        )
        evidence.append(
            PublicEvidence(
                evidence_id=f"E{index}",
                id=result_item.passage.id,
                document_id=result_item.passage.document_id,
                title=result_item.passage.title,
                category=result_item.passage.category,
                text=result_item.passage.text,
                sources=sources,
            )
        )

    conflict_sources: list[PublicSource] = []
    if result.conflict_group is not None and organization is not None:
        conflict_sources = _sources_by_ids(
            db, organization.id, result.conflict_group.source_ids
        )
    return PublicAskResponse(
        status=result.status,
        scope=result.scope,
        answer=result.answer,
        answer_id=result.answer_id,
        citation_ids=list(result.citation_ids),
        message=result.message,
        evidence=evidence,
        conflict_sources=conflict_sources,
    )


@router.post("/api/public/feedback", response_model=PublicFeedbackResponse)
def submit_public_feedback(
    payload: PublicFeedbackRequest,
    request: Request,
    db: Session = Depends(get_session),
) -> PublicFeedbackResponse:
    _check_rate(request, db, "feedback")
    try:
        create_feedback(
            db,
            payload.answer_id,
            payload.feedback_type,
            payload.comment,
        )
    except FeedbackTargetNotFound as exc:
        raise HTTPException(status_code=404, detail="回答不存在或已超过可反馈时间") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return PublicFeedbackResponse()
