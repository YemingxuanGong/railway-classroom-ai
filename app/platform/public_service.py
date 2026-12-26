"""公开端只读取当前已发布版本及已审核来源。"""

from __future__ import annotations

import copy
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.corpus import Passage
from app.platform.models import (
    ContentVersion,
    Exhibit,
    Exhibition,
    Organization,
    SourceRecord,
    Zone,
)
from app.retrieval import SearchResult


PUBLIC_MODES = ("public", "student", "advanced", "teacher")


class PublishedExhibitNotFound(LookupError):
    """机构、展项不存在、未发布或已撤回。"""


@dataclass(frozen=True, slots=True)
class PublishedExhibitView:
    organization: Organization
    exhibition: Exhibition
    zone: Zone
    exhibit: Exhibit
    version: ContentVersion
    modes: dict
    sources: tuple[SourceRecord, ...]


def get_published_exhibit(
    db: Session,
    org_slug: str,
    exhibit_slug: str,
) -> PublishedExhibitView:
    """按机构 slug 与展项 slug 读取当前发布版本，草稿和旧版本不可见。"""

    organization = db.query(Organization).filter_by(slug=org_slug).one_or_none()
    if organization is None:
        raise PublishedExhibitNotFound("公开内容不存在")

    exhibit = (
        db.query(Exhibit)
        .filter(
            Exhibit.organization_id == organization.id,
            Exhibit.slug == exhibit_slug,
            Exhibit.published_version_id.is_not(None),
        )
        .one_or_none()
    )
    if exhibit is None:
        raise PublishedExhibitNotFound("公开内容不存在")

    version = (
        db.query(ContentVersion)
        .filter(
            ContentVersion.id == exhibit.published_version_id,
            ContentVersion.organization_id == organization.id,
            ContentVersion.exhibit_id == exhibit.id,
            ContentVersion.state == "published",
        )
        .one_or_none()
    )
    if version is None:
        raise PublishedExhibitNotFound("公开内容不存在")

    zone = (
        db.query(Zone)
        .filter(
            Zone.id == exhibit.zone_id,
            Zone.organization_id == organization.id,
        )
        .one_or_none()
    )
    if zone is None:
        raise PublishedExhibitNotFound("公开内容不存在")

    exhibition = (
        db.query(Exhibition)
        .filter(
            Exhibition.id == zone.exhibition_id,
            Exhibition.organization_id == organization.id,
            Exhibition.status == "active",
        )
        .one_or_none()
    )
    if exhibition is None:
        raise PublishedExhibitNotFound("公开内容不存在")

    approved_sources = tuple(
        source
        for source in version.sources
        if source.organization_id == organization.id and source.review_state == "approved"
    )
    return PublishedExhibitView(
        organization=organization,
        exhibition=exhibition,
        zone=zone,
        exhibit=exhibit,
        version=version,
        modes=copy.deepcopy(version.body_json or {}),
        sources=approved_sources,
    )


def build_reviewed_evidence(
    view: PublishedExhibitView,
    mode: str,
) -> list[SearchResult]:
    """从已审核版本构造一个当前模式的可检索文本；空模式回退大众模式。"""

    if mode not in PUBLIC_MODES:
        raise ValueError("讲解模式不存在")

    selected = view.modes.get(mode) or {}
    body = str(selected.get("body") or "").strip()
    used_mode = mode
    if not body:
        selected = view.modes.get("public") or {}
        body = str(selected.get("body") or "").strip()
        used_mode = "public"
    if not body:
        return []

    title = str(selected.get("title") or view.exhibit.title).strip()
    passage = Passage(
        id=f"published:{view.exhibit.id}:{view.version.id}:{used_mode}",
        document_id=view.exhibit.id,
        document_title=view.exhibit.title,
        title=title,
        category="展项讲解",
        text=body,
        source_ids=tuple(source.id for source in view.sources),
    )
    return [
        SearchResult(
            passage=passage,
            score=1.0,
            matched_terms=(),
        )
    ]
