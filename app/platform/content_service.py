"""展项内容版本与审核状态机。"""

from __future__ import annotations

import copy

from sqlalchemy.orm import Session

from app.platform.models import (
    AuditLog,
    ContentVersion,
    Exhibit,
    Membership,
    ReviewAction,
    SourceRecord,
    Zone,
    utcnow,
)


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
        fields = (
            source.title,
            source.publisher,
            source.url,
            source.published_on,
            source.accessed_on,
            source.rights_basis,
        )
        if any(not (value or "").strip() for value in fields):
            raise SourceReadinessError("资料来源信息不完整，不能发布")
        if not source.url.startswith(("http://", "https://")):
            raise SourceReadinessError("资料来源链接必须是 http 或 https")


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
    _write_audit(db, organization_id, created_by, "exhibit", exhibit.id, "create_draft")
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


def _copy_version_as_draft(
    db: Session,
    version: ContentVersion,
    actor_id: str,
) -> ContentVersion:
    draft = ContentVersion(
        organization_id=version.organization_id,
        exhibit_id=version.exhibit_id,
        version_number=version.version_number + 1,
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
