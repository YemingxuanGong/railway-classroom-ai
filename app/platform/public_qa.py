"""公开问答的证据规划：当前展项优先，机构已发布内容兜底。"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.platform.models import ConflictGroup, Exhibit, Exhibition, Zone
from app.platform.public_service import (
    PublishedExhibitView,
    build_reviewed_evidence,
    get_published_exhibit,
)
from app.retrieval import RetrievalEngine, SearchResult


@dataclass(frozen=True, slots=True)
class VisitorQuestion:
    org_slug: str
    exhibit_slug: str
    mode: str
    question: str


@dataclass(frozen=True, slots=True)
class EvidencePlan:
    scope: str
    evidence: tuple[SearchResult, ...]
    conflict_group: ConflictGroup | None = None


def _search(evidence: list[SearchResult], question: str) -> tuple[SearchResult, ...]:
    """使用统一 RetrievalEngine 检索公开证据。

    单个公开展项只有一段正文时 BM25 的小语料 IDF 可能为负；评分下限设为 0，
    但分词、排除词、关键词覆盖门槛和排序仍全部由统一引擎执行。
    """

    if not evidence:
        return ()
    passages = tuple(result.passage for result in evidence)
    engine = RetrievalEngine(passages, min_score=0.0, min_coverage=0.5)
    return engine.search(question, top_k=3).results


def _other_published_slugs(
    db: Session,
    organization_id: str,
    excluded_exhibit_id: str,
) -> list[str]:
    rows = (
        db.query(Exhibit.slug)
        .join(Zone, Zone.id == Exhibit.zone_id)
        .join(Exhibition, Exhibition.id == Zone.exhibition_id)
        .filter(
            Exhibit.organization_id == organization_id,
            Exhibit.id != excluded_exhibit_id,
            Exhibit.published_version_id.is_not(None),
            Zone.organization_id == organization_id,
            Exhibition.organization_id == organization_id,
            Exhibition.status == "active",
        )
        .all()
    )
    return [row[0] for row in rows]


def _conflict_for_evidence(
    db: Session,
    organization_id: str,
    evidence: tuple[SearchResult, ...],
) -> tuple[bool, ConflictGroup | None]:
    exhibit_ids = {result.passage.document_id for result in evidence}
    if not exhibit_ids:
        return False, None
    conflicting_exhibit = (
        db.query(Exhibit)
        .filter(
            Exhibit.organization_id == organization_id,
            Exhibit.id.in_(exhibit_ids),
            Exhibit.conflict_group_id.is_not(None),
        )
        .order_by(Exhibit.id)
        .first()
    )
    if conflicting_exhibit is None:
        return False, None
    group = (
        db.query(ConflictGroup)
        .filter_by(
            id=conflicting_exhibit.conflict_group_id,
            organization_id=organization_id,
        )
        .one_or_none()
    )
    return True, group


def plan_evidence(db: Session, question: VisitorQuestion) -> EvidencePlan:
    """返回当前展项、机构兜底、不可用或冲突四种证据计划。"""

    try:
        current = get_published_exhibit(db, question.org_slug, question.exhibit_slug)
    except LookupError:
        return EvidencePlan(scope="unavailable", evidence=())

    if current.exhibit.conflict_group_id:
        group = (
            db.query(ConflictGroup)
            .filter_by(
                id=current.exhibit.conflict_group_id,
                organization_id=current.organization.id,
            )
            .one_or_none()
        )
        if group is None:
            return EvidencePlan(scope="unavailable", evidence=())
        return EvidencePlan(scope="conflict", evidence=(), conflict_group=group)

    matched = _search(build_reviewed_evidence(current, question.mode), question.question)
    if matched:
        return EvidencePlan(scope="exhibit", evidence=matched)

    collection_evidence: list[SearchResult] = []
    for slug in _other_published_slugs(db, current.organization.id, current.exhibit.id):
        try:
            view = get_published_exhibit(db, question.org_slug, slug)
        except LookupError:
            continue
        collection_evidence.extend(build_reviewed_evidence(view, question.mode))

    matched = _search(collection_evidence, question.question)
    if matched:
        has_conflict, group = _conflict_for_evidence(
            db, current.organization.id, matched
        )
        if has_conflict:
            if group is None:
                return EvidencePlan(scope="unavailable", evidence=())
            return EvidencePlan(scope="conflict", evidence=(), conflict_group=group)
        return EvidencePlan(scope="collection", evidence=matched)
    return EvidencePlan(scope="unavailable", evidence=())