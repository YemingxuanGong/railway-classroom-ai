"""计划 4 正式内容包的幂等导入和 V1 验收统计。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.platform.content_service import (
    approve_and_publish,
    attach_approved_sources,
    create_exhibit_draft,
    create_reviewed_source,
    submit_for_review,
)
from app.platform.models import (
    AuditLog,
    ContentVersion,
    Exhibit,
    Exhibition,
    Membership,
    Organization,
    SourceRecord,
    User,
    Zone,
)
from app.platform.v1_content import (
    PUBLIC_MODES,
    V1ContentPackage,
    load_v1_content,
    validate_v1_content,
)


class V1SeedError(ValueError):
    """导入参数、账号角色或显式发布确认不满足要求。"""


@dataclass(frozen=True, slots=True)
class SeedResult:
    created_sources: int
    reused_sources: int
    created_zones: int
    created_exhibits: int
    submitted_versions: int
    published_versions: int
    skipped_existing: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class V1AcceptanceReport:
    ready: bool
    zone_count: int
    published_exhibits: int
    missing_exhibits: tuple[str, ...]
    incomplete_modes: tuple[str, ...]
    missing_sources: tuple[str, ...]


def _organization(db: Session, slug: str) -> Organization:
    organization = db.query(Organization).filter_by(slug=slug.strip().lower()).one_or_none()
    if organization is None:
        raise V1SeedError("机构不存在")
    return organization


def _member(db: Session, organization_id: str, email: str, roles: set[str], label: str) -> User:
    normalized = email.strip().lower()
    user = db.query(User).filter_by(email=normalized).one_or_none()
    if user is None:
        raise V1SeedError(f"{label}账号不存在")
    membership = (
        db.query(Membership)
        .filter_by(organization_id=organization_id, user_id=user.id)
        .one_or_none()
    )
    if membership is None or membership.role not in roles:
        raise V1SeedError(f"{label}账号没有所需机构角色")
    return user


def _get_or_create_exhibition(
    db: Session,
    organization_id: str,
    actor_id: str,
    package: V1ContentPackage,
) -> tuple[Exhibition, bool]:
    exhibition = (
        db.query(Exhibition)
        .filter_by(organization_id=organization_id, title=package.title)
        .order_by(Exhibition.created_at.asc())
        .first()
    )
    if exhibition is not None:
        return exhibition, False
    exhibition = Exhibition(
        organization_id=organization_id,
        slug=package.slug,
        title=package.title,
    )
    db.add(exhibition)
    db.flush()
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=actor_id,
            entity_type="exhibition",
            entity_id=exhibition.id,
            action="create_from_v1",
            metadata_json={"slug": exhibition.slug, "title": exhibition.title},
        )
    )
    db.commit()
    return exhibition, True


def _get_or_create_zone(
    db: Session,
    organization_id: str,
    actor_id: str,
    exhibition: Exhibition,
    zone_slug: str,
    zone_title: str,
) -> tuple[Zone, bool]:
    zone = (
        db.query(Zone)
        .filter_by(
            organization_id=organization_id,
            exhibition_id=exhibition.id,
            title=zone_title,
        )
        .order_by(Zone.created_at.asc())
        .first()
    )
    if zone is not None:
        return zone, False
    zone = Zone(
        organization_id=organization_id,
        exhibition_id=exhibition.id,
        slug=zone_slug,
        title=zone_title,
    )
    db.add(zone)
    db.flush()
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=actor_id,
            entity_type="zone",
            entity_id=zone.id,
            action="create_from_v1",
            metadata_json={"slug": zone.slug, "title": zone.title},
        )
    )
    db.commit()
    return zone, True


def _get_or_create_source(
    db: Session,
    organization_id: str,
    reviewer_id: str,
    source,
) -> tuple[SourceRecord, bool]:
    existing = (
        db.query(SourceRecord)
        .filter_by(organization_id=organization_id, url=source.url)
        .order_by(SourceRecord.created_at.asc())
        .first()
    )
    if existing is not None:
        return existing, False
    created = create_reviewed_source(
        db,
        organization_id,
        reviewer_id,
        source.title,
        source.publisher,
        source.url,
        source.published_on,
        source.accessed_on,
        source.rights_basis,
    )
    return created, True


def _populate_seed_draft(
    db: Session,
    organization_id: str,
    actor_id: str,
    version: ContentVersion,
    exhibit_spec,
    source_ids: list[str],
) -> None:
    version.body_json = {
        mode_name: {
            "title": exhibit_spec.modes[mode_name].title,
            "body": exhibit_spec.modes[mode_name].body,
            "suggested_questions": list(exhibit_spec.modes[mode_name].suggested_questions),
        }
        for mode_name in PUBLIC_MODES
    }
    version.contains_ai_draft = True
    attach_approved_sources(db, version, organization_id, source_ids)
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=actor_id,
            entity_type="content_version",
            entity_id=version.id,
            action="edit_draft",
            metadata_json={
                "seed": "exhibition_v1",
                "contains_ai_draft": True,
                "source_count": len(source_ids),
            },
        )
    )
    db.commit()


def seed_v1_content(
    db: Session,
    package: V1ContentPackage,
    *,
    org_slug: str,
    editor_email: str,
    reviewer_email: str | None = None,
    publish: bool = False,
    confirm_reviewed: bool = False,
) -> SeedResult:
    """幂等导入正式内容；未显式确认时只创建并提交待审核版本。"""

    validate_v1_content(package)
    organization = _organization(db, org_slug)
    editor = _member(db, organization.id, editor_email, {"owner", "editor"}, "编辑")
    if not reviewer_email:
        raise V1SeedError("导入正式内容必须提供 reviewer_email 以登记资料来源")
    if publish and reviewer_email.strip().lower() == editor.email:
        raise V1SeedError("编辑和审核必须由不同账号完成")
    reviewer = _member(db, organization.id, reviewer_email, {"owner", "reviewer"}, "审核")
    if publish and not confirm_reviewed:
        raise V1SeedError("发布正式内容必须显式传入 confirm_reviewed")

    source_records: dict[str, SourceRecord] = {}
    created_sources = 0
    reused_sources = 0
    for source_id, source in package.sources.items():
        record, created = _get_or_create_source(db, organization.id, reviewer.id, source)
        source_records[source_id] = record
        created_sources += int(created)
        reused_sources += int(not created)

    exhibition, _ = _get_or_create_exhibition(db, organization.id, editor.id, package)
    zone_by_slug: dict[str, Zone] = {}
    created_zones = 0
    for zone in package.zones:
        record, created = _get_or_create_zone(
            db,
            organization.id,
            editor.id,
            exhibition,
            zone.slug,
            zone.title,
        )
        zone_by_slug[zone.slug] = record
        created_zones += int(created)

    created_exhibits = 0
    submitted_versions = 0
    published_versions = 0
    skipped_existing: list[str] = []
    for exhibit_spec in package.exhibits:
        exhibit = (
            db.query(Exhibit)
            .filter_by(organization_id=organization.id, slug=exhibit_spec.slug)
            .one_or_none()
        )
        if exhibit is not None:
            skipped_existing.append(exhibit_spec.slug)
            if publish and exhibit.published_version_id is None and exhibit.latest_version_id:
                version = db.get(ContentVersion, exhibit.latest_version_id)
                if (
                    version is not None
                    and version.state == "pending_review"
                    and version.submitted_by == editor.id
                    and version.contains_ai_draft
                ):
                    approve_and_publish(
                        db,
                        organization.id,
                        version.id,
                        reviewer.id,
                        "计划4内容包经人工确认后发布",
                    )
                    published_versions += 1
            continue

        version = create_exhibit_draft(
            db,
            organization.id,
            zone_by_slug[exhibit_spec.zone_slug].id,
            exhibit_spec.slug,
            exhibit_spec.title,
            editor.id,
        )
        _populate_seed_draft(
            db,
            organization.id,
            editor.id,
            version,
            exhibit_spec,
            [source_records[source_id].id for source_id in exhibit_spec.source_ids],
        )
        submit_for_review(db, organization.id, version.id, editor.id)
        created_exhibits += 1
        submitted_versions += 1
        if publish:
            approve_and_publish(
                db,
                organization.id,
                version.id,
                reviewer.id,
                "计划4内容包经人工确认后发布",
            )
            published_versions += 1

    return SeedResult(
        created_sources=created_sources,
        reused_sources=reused_sources,
        created_zones=created_zones,
        created_exhibits=created_exhibits,
        submitted_versions=submitted_versions,
        published_versions=published_versions,
        skipped_existing=tuple(skipped_existing),
    )


def inspect_v1_acceptance(
    db: Session,
    org_slug: str,
    package: V1ContentPackage | None = None,
) -> V1AcceptanceReport:
    """检查当前机构是否具备 4 个展区、12 个完整且已发布的正式展项。"""

    content = package or load_v1_content()
    organization = _organization(db, org_slug)
    expected_zone_titles = {zone.title for zone in content.zones}
    zone_count = (
        db.query(Zone)
        .filter(Zone.organization_id == organization.id, Zone.title.in_(expected_zone_titles))
        .count()
    )

    missing_exhibits: list[str] = []
    incomplete_modes: list[str] = []
    missing_sources: list[str] = []
    published = 0
    for exhibit_spec in content.exhibits:
        exhibit = (
            db.query(Exhibit)
            .filter_by(organization_id=organization.id, slug=exhibit_spec.slug)
            .one_or_none()
        )
        version = (
            db.get(ContentVersion, exhibit.published_version_id)
            if exhibit is not None and exhibit.published_version_id
            else None
        )
        if version is None or version.state != "published":
            missing_exhibits.append(exhibit_spec.slug)
            continue
        published += 1
        body_json = version.body_json or {}
        missing_modes = [
            mode_name
            for mode_name in PUBLIC_MODES
            if len(str((body_json.get(mode_name) or {}).get("body") or "").strip()) < 40
        ]
        if missing_modes:
            incomplete_modes.append(f"{exhibit_spec.slug}:{','.join(missing_modes)}")
        if not version.sources:
            missing_sources.append(exhibit_spec.slug)

    ready = (
        zone_count == 4
        and published == 12
        and not missing_exhibits
        and not incomplete_modes
        and not missing_sources
    )
    return V1AcceptanceReport(
        ready=ready,
        zone_count=zone_count,
        published_exhibits=published,
        missing_exhibits=tuple(missing_exhibits),
        incomplete_modes=tuple(incomplete_modes),
        missing_sources=tuple(missing_sources),
    )


def _env_enabled(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def seed_v1_from_environment(
    db: Session,
    environment: Mapping[str, str],
) -> SeedResult | None:
    """Render 免费实例可用的一次性启动导入开关。

    只有 ``SEED_V1_CONTENT=true`` 才执行；默认只创建待审核草稿。
    发布必须同时设置 ``SEED_V1_PUBLISH=true`` 和
    ``SEED_V1_CONFIRM_REVIEWED=true``，确保人工确认是独立显式动作。
    """

    if not _env_enabled(environment.get("SEED_V1_CONTENT")):
        return None
    return seed_v1_content(
        db,
        load_v1_content(),
        org_slug=environment.get("SEED_V1_ORG", "hunan-demo"),
        editor_email=environment.get(
            "SEED_V1_EDITOR_EMAIL", "editor@hunan-demo.local"
        ),
        reviewer_email=environment.get(
            "SEED_V1_REVIEWER_EMAIL", "owner@hunan-demo.local"
        ),
        publish=_env_enabled(environment.get("SEED_V1_PUBLISH")),
        confirm_reviewed=_env_enabled(environment.get("SEED_V1_CONFIRM_REVIEWED")),
    )
