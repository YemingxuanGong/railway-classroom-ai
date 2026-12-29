"""展项内容版本与审核状态机。"""

from __future__ import annotations

import copy
from urllib.parse import urlparse

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.corpus import Passage
from app.platform.public_qa import (
    DIRECT_MIN_COVERAGE,
    MODE_FALLBACK_ORDER,
    _search,
)
from app.platform.models import (
    AuditLog,
    ConflictGroup,
    ContentVersion,
    Exhibit,
    Membership,
    ReviewAction,
    SourceRecord,
    Zone,
    utcnow,
)
from app.retrieval import SearchResult


class ResourceNotFound(ValueError):
    pass


class PermissionDenied(ValueError):
    pass


class InvalidTransition(ValueError):
    pass


class ReviewSeparationError(ValueError):
    pass


class SourceReadinessError(ValueError):
    pass


def _validate_body_not_empty(version: ContentVersion) -> None:
    modes = ("public", "student", "advanced", "teacher")
    has_body = any(
        ((version.body_json or {}).get(mode) or {}).get("body", "").strip()
        for mode in modes
    )
    if not has_body:
        raise InvalidTransition("至少一个讲解模式需要非空正文")


def _evidence_for_body_mode(
    version: ContentVersion,
    mode: str,
) -> list[SearchResult]:
    """为草稿的单个模式构造与公开检索一致的最小证据片段。"""

    body_json = version.body_json or {}
    selected = body_json.get(mode) or {}
    body = str(selected.get("body") or "").strip()
    if not body:
        return []
    title = str(selected.get("title") or "推荐问题验证").strip()
    return [
        SearchResult(
            passage=Passage(
                id=f"draft:{version.id}:{mode}",
                document_id=version.exhibit_id,
                document_title=title,
                title=title,
                category="展项讲解",
                text=body,
                source_ids=tuple(source.id for source in version.sources),
            ),
            score=1.0,
            matched_terms=(),
        )
    ]


def validate_suggested_questions(version: ContentVersion) -> None:
    """确保可点击的推荐问题能由同一展项当前模式或其他模式命中。"""

    modes = ("public", "student", "advanced", "teacher")
    failures: list[str] = []
    for mode in modes:
        mode_content = (version.body_json or {}).get(mode) or {}
        questions = mode_content.get("suggested_questions") or []
        if not questions:
            continue
        candidate_modes = (mode, *MODE_FALLBACK_ORDER[mode])
        evidence_by_mode = {
            candidate_mode: _evidence_for_body_mode(version, candidate_mode)
            for candidate_mode in candidate_modes
        }
        for question in questions:
            matched = False
            for candidate_mode in candidate_modes:
                if _search(
                    evidence_by_mode[candidate_mode],
                    question,
                    min_coverage=DIRECT_MIN_COVERAGE,
                ):
                    matched = True
                    break
            if not matched:
                failures.append(f"{mode}：{question}")

    if failures:
        preview = "；".join(failures[:3])
        suffix = f"等 {len(failures)} 个问题" if len(failures) > 3 else ""
        raise ValueError(
            "以下推荐问题无法从本展项的已填写正文中检索到证据，请修改问题或补充正文后再提交审核："
            f"{preview}{suffix}"
        )


def get_version_for_org(db: Session, organization_id: str, version_id: str) -> ContentVersion:
    version = (
        db.query(ContentVersion)
        .filter(
            ContentVersion.id == version_id,
            ContentVersion.organization_id == organization_id,
        )
        .one_or_none()
    )
    if version is None:
        raise ResourceNotFound("内容版本不存在")
    return version


def get_source_for_org(db: Session, organization_id: str, source_id: str) -> SourceRecord:
    source = (
        db.query(SourceRecord)
        .filter(
            SourceRecord.id == source_id,
            SourceRecord.organization_id == organization_id,
        )
        .one_or_none()
    )
    if source is None:
        raise ResourceNotFound("资料来源不存在")
    return source


def _validate_source_record(source: SourceRecord) -> None:
    fields = {
        "标题": source.title,
        "发布机构": source.publisher,
        "链接": source.url,
        "发布日期": source.published_on,
        "访问日期": source.accessed_on,
        "权利依据": source.rights_basis,
    }
    for label, value in fields.items():
        normalized = (value or "").strip()
        if not normalized:
            raise SourceReadinessError(f"资料来源{label}不能为空")
        if label == "权利依据" and (
            normalized in {"未知", "unknown"} or len(normalized) < 2
        ):
            raise SourceReadinessError("资料来源权利依据不明确，不能发布")
    parsed_url = urlparse((source.url or "").strip())
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise SourceReadinessError("资料来源链接必须是有效的 http 或 https 地址")


def _assert_role(db: Session, organization_id: str, user_id: str, allowed: set[str]) -> None:
    membership = (
        db.query(Membership)
        .filter(
            Membership.organization_id == organization_id,
            Membership.user_id == user_id,
        )
        .one_or_none()
    )
    if membership is None or membership.role not in allowed:
        raise PermissionDenied("没有执行该操作的机构权限")


def _write_audit(
    db: Session,
    organization_id: str,
    actor_id: str,
    entity_type: str,
    entity_id: str,
    action: str,
    metadata: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=actor_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            metadata_json=metadata or {},
        )
    )


def validate_sources_ready(db: Session, version: ContentVersion) -> None:
    if not version.sources:
        raise SourceReadinessError("发布内容至少需要一个资料来源")
    for source in version.sources:
        _validate_source_record(source)


def create_reviewed_source(
    db: Session,
    organization_id: str,
    actor_id: str,
    title: str,
    publisher: str,
    url: str,
    published_on: str,
    accessed_on: str,
    rights_basis: str,
) -> SourceRecord:
    """审核员或机构负责人创建不可变的已审核来源记录。"""

    _assert_role(db, organization_id, actor_id, {"owner", "reviewer"})
    source = SourceRecord(
        organization_id=organization_id,
        title=title,
        publisher=publisher,
        url=url,
        published_on=published_on,
        accessed_on=accessed_on,
        rights_basis=rights_basis,
        review_state="approved",
    )
    _validate_source_record(source)
    db.add(source)
    db.flush()
    _write_audit(
        db,
        organization_id,
        actor_id,
        "source_record",
        source.id,
        "create",
        {"title": source.title},
    )
    db.commit()
    return source


def attach_approved_sources(
    db: Session,
    version: ContentVersion,
    organization_id: str,
    source_ids: list[str],
) -> None:
    """把本机构已审核来源绑定到当前草稿，由调用方统一提交事务。"""

    if version.state != "draft":
        raise InvalidTransition("只有草稿版本可以绑定资料来源")
    unique_ids = list(dict.fromkeys(source_ids))
    if len(unique_ids) > 30:
        raise ValueError("单个版本最多绑定 30 个来源")
    sources = (
        db.query(SourceRecord)
        .filter(
            SourceRecord.organization_id == organization_id,
            SourceRecord.id.in_(unique_ids),
        )
        .all()
    )
    if len(sources) != len(unique_ids):
        raise ResourceNotFound("绑定列表中包含不存在的资料来源")
    if any(source.review_state != "approved" for source in sources):
        raise SourceReadinessError("只有审核通过的来源可以绑定到内容")
    version.sources = sources


def mark_conflicting_sources(
    db: Session,
    organization_id: str,
    source_ids: list[str],
    reviewer_id: str,
    scope_note: str,
) -> ConflictGroup:
    _assert_role(db, organization_id, reviewer_id, {"owner", "reviewer"})
    normalized_scope_note = (scope_note or "").strip()
    if not normalized_scope_note:
        raise ValueError("冲突范围说明不能为空")
    unique_ids = list(dict.fromkeys(source_ids))
    if len(unique_ids) < 2:
        raise ValueError("冲突组至少需要两个来源")

    sources = (
        db.query(SourceRecord)
        .filter(
            SourceRecord.organization_id == organization_id,
            SourceRecord.id.in_(unique_ids),
        )
        .all()
    )
    if len(sources) != len(unique_ids):
        raise ResourceNotFound("冲突组中存在不存在的资料来源")
    for source in sources:
        if source.review_state != "approved":
            raise SourceReadinessError("只有审核通过的来源可以加入冲突组")

    group = ConflictGroup(
        organization_id=organization_id,
        reviewer_id=reviewer_id,
        scope_note=normalized_scope_note,
        source_ids=unique_ids,
    )
    db.add(group)
    db.flush()
    _write_audit(
        db,
        organization_id,
        reviewer_id,
        "conflict_group",
        group.id,
        "create",
        {"source_ids": unique_ids, "scope_note": group.scope_note},
    )
    db.commit()
    return group


def create_exhibit_draft(
    db: Session,
    organization_id: str,
    zone_id: str,
    slug: str,
    title: str,
    created_by: str,
) -> ContentVersion:
    _assert_role(db, organization_id, created_by, {"owner", "editor"})
    zone = db.get(Zone, zone_id)
    if zone is None or zone.organization_id != organization_id:
        raise ResourceNotFound("展区不存在")

    exhibit = Exhibit(
        organization_id=organization_id,
        zone_id=zone_id,
        slug=slug,
        title=title,
    )
    db.add(exhibit)
    db.flush()
    version = ContentVersion(
        organization_id=organization_id,
        exhibit_id=exhibit.id,
        version_number=1,
        state="draft",
        body_json={
            mode: {"title": title, "body": "", "suggested_questions": []}
            for mode in ("public", "student", "advanced", "teacher")
        },
        contains_ai_draft=False,
        created_by=created_by,
    )
    db.add(version)
    db.flush()
    exhibit.latest_version_id = version.id
    _write_audit(
        db,
        organization_id,
        created_by,
        "exhibit",
        exhibit.id,
        "create_draft",
        {"slug": exhibit.slug, "title": exhibit.title},
    )
    db.commit()
    return version


def submit_for_review(
    db: Session,
    organization_id: str,
    version_id: str,
    actor_id: str,
) -> ContentVersion:
    version = get_version_for_org(db, organization_id, version_id)
    _assert_role(db, organization_id, actor_id, {"owner", "editor"})
    if version.state != "draft":
        raise InvalidTransition("只有草稿可以提交审核")
    _validate_body_not_empty(version)
    validate_suggested_questions(version)
    version.state = "pending_review"
    version.submitted_by = actor_id
    version.submitted_at = utcnow()
    _write_audit(db, organization_id, actor_id, "content_version", version.id, "submit")
    db.commit()
    return version


def approve_and_publish(
    db: Session,
    organization_id: str,
    version_id: str,
    reviewer_id: str,
    comment: str,
) -> ContentVersion:
    version = get_version_for_org(db, organization_id, version_id)
    if version.state != "pending_review":
        raise InvalidTransition("只有待审核版本可以发布")
    _validate_body_not_empty(version)
    if version.submitted_by == reviewer_id:
        raise ReviewSeparationError("提交版本的人不能批准该版本")
    _assert_role(db, organization_id, reviewer_id, {"owner", "reviewer"})
    validate_sources_ready(db, version)

    version.state = "published"
    version.reviewed_by = reviewer_id
    version.review_comment = comment
    version.reviewed_at = utcnow()
    version.published_at = utcnow()

    exhibit = db.get(Exhibit, version.exhibit_id)
    if exhibit.latest_version_id != version.id:
        raise InvalidTransition("只能批准该展项当前最新的待审核版本")
    if exhibit.published_version_id:
        previous = db.get(ContentVersion, exhibit.published_version_id)
        if previous is not None:
            previous.state = "superseded"
    exhibit.published_version_id = version.id
    exhibit.latest_version_id = version.id
    db.add(ReviewAction.from_version(version, reviewer_id, "publish", comment))
    _write_audit(db, organization_id, reviewer_id, "content_version", version.id, "publish")
    db.commit()
    return version


def withdraw_version(
    db: Session,
    organization_id: str,
    version_id: str,
    actor_id: str,
    reason: str,
) -> ContentVersion:
    version = get_version_for_org(db, organization_id, version_id)
    _assert_role(db, organization_id, actor_id, {"owner", "reviewer"})
    exhibit = db.get(Exhibit, version.exhibit_id)
    if version.state != "published" or exhibit.published_version_id != version.id:
        raise InvalidTransition("只能撤回当前发布版本")
    version.state = "withdrawn"
    version.withdrawn_reason = reason
    version.withdrawn_at = utcnow()
    exhibit.published_version_id = None
    _write_audit(db, organization_id, actor_id, "content_version", version.id, "withdraw", {"reason": reason})
    db.commit()
    return version


def _next_version_number(db: Session, exhibit_id: str) -> int:
    current_max = db.query(func.max(ContentVersion.version_number)).filter(
        ContentVersion.exhibit_id == exhibit_id
    ).scalar()
    return (current_max or 0) + 1


def _copy_version_as_draft(
    db: Session,
    version: ContentVersion,
    actor_id: str,
) -> ContentVersion:
    draft = ContentVersion(
        organization_id=version.organization_id,
        exhibit_id=version.exhibit_id,
        version_number=_next_version_number(db, version.exhibit_id),
        state="draft",
        body_json=copy.deepcopy(version.body_json or {}),
        contains_ai_draft=version.contains_ai_draft,
        created_by=actor_id,
    )
    draft.sources.extend(version.sources)
    db.add(draft)
    db.flush()
    exhibit = db.get(Exhibit, version.exhibit_id)
    exhibit.latest_version_id = draft.id
    _write_audit(db, version.organization_id, actor_id, "content_version", draft.id, "create_revision")
    db.commit()
    return draft


def create_revision_from_published(
    db: Session,
    organization_id: str,
    version_id: str,
    actor_id: str,
) -> ContentVersion:
    version = get_version_for_org(db, organization_id, version_id)
    _assert_role(db, organization_id, actor_id, {"owner", "editor"})
    if version.state != "published":
        raise InvalidTransition("只有已发布版本可以创建修订草稿")
    return _copy_version_as_draft(db, version, actor_id)


def restore_version_as_draft(
    db: Session,
    organization_id: str,
    version_id: str,
    actor_id: str,
) -> ContentVersion:
    version = get_version_for_org(db, organization_id, version_id)
    _assert_role(db, organization_id, actor_id, {"owner", "editor"})
    if version.state not in {"published", "superseded", "withdrawn"}:
        raise InvalidTransition("该版本不能恢复为新草稿")
    return _copy_version_as_draft(db, version, actor_id)
