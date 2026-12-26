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
from app.retrieval import OUT_OF_SCOPE_PATTERN, SearchResult, tokenize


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


def _search(passages: list[SearchResult], question: str) -> tuple[SearchResult, ...]:
    if not passages:
        return ()
    if OUT_OF_SCOPE_PATTERN.search(question):
        return ()
    query_tokens = tuple(dict.fromkeys(tokenize(question)))
    if not query_tokens:
        return ()

    # 公开展项通常只有少量已发布正文，BM25 的小语料 IDF 会变成负值。
    # 这里继续使用项目分词与范围规则，以关键词覆盖作为小语料证据门槛。
    matches: list[SearchResult] = []
    for original in passages:
        passage = original.passage
        document_terms = set(
            tokenize(f"{passage.title} {passage.document_title} {passage.text}")
        )
        matched_terms = tuple(term for term in query_tokens if term in document_terms)
        coverage = len(matched_terms) / len(query_tokens)
        if coverage < 0.5:
            continue
        matches.append(
            SearchResult(
                passage=passage,
                score=coverage,
                matched_terms=matched_terms,
            )
        )
    matches.sort(key=lambda result: (-result.score, result.passage.id))
    return tuple(matches[:3])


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

    current_evidence = build_reviewed_evidence(current, question.mode)
    matched = _search(current_evidence, question.question)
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
        return EvidencePlan(scope="collection", evidence=matched)
    return EvidencePlan(scope="unavailable", evidence=())
