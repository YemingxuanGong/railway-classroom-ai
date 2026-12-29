"""公开问答的证据规划：当前展项优先，机构已发布内容兜底。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Callable, Protocol
from uuid import uuid4

from sqlalchemy.orm import Session

from app.llm import ChatModel, ModelNotConfigured, ModelRequestError
from app.platform.models import ConflictGroup, Exhibit, Exhibition, Zone, utcnow
from app.platform.public_models import AnswerRecord
from app.platform.public_service import (
    PublishedExhibitView,
    build_reviewed_evidence,
    get_published_exhibit,
)
from app.platform.quota import increment_usage_counter
from app.qa import QAService
from app.retrieval import OUT_OF_SCOPE_PATTERN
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
    organization_id: str | None = None
    exhibit_id: str | None = None
    content_version_id: str | None = None


class QuotaReservation(Protocol):
    def consume(self) -> None: ...

    def release(self) -> None: ...


class QuotaGate(Protocol):
    def reserve_ai_call(
        self, db: Session, organization_id: str
    ) -> QuotaReservation | None: ...


@dataclass(frozen=True, slots=True)
class PublicAnswer:
    status: str
    scope: str
    answer: str | None
    answer_id: str | None
    citation_ids: tuple[str, ...]
    evidence: tuple[SearchResult, ...]
    conflict_group: ConflictGroup | None
    message: str


class _AllowAllQuota:
    class _Reservation:
        def consume(self) -> None:
            return None

        def release(self) -> None:
            return None

    def reserve_ai_call(
        self, db: Session, organization_id: str
    ) -> QuotaReservation | None:
        return self._Reservation()


MODE_MAX_CHARS = {
    "public": 260,
    "student": 500,
    "advanced": 800,
    "teacher": 1200,
}

DIRECT_MIN_COVERAGE = 0.25
FALLBACK_MIN_COVERAGE = 0.5
MODE_FALLBACK_ORDER = {
    "public": ("student", "advanced", "teacher"),
    "student": ("public", "advanced", "teacher"),
    "advanced": ("student", "public", "teacher"),
    "teacher": ("advanced", "student", "public"),
}


def _search(
    evidence: list[SearchResult],
    question: str,
    *,
    min_coverage: float = FALLBACK_MIN_COVERAGE,
) -> tuple[SearchResult, ...]:
    """使用统一 RetrievalEngine 检索公开证据。

    单个公开展项只有一段正文时 BM25 的小语料 IDF 可能为负；评分下限设为 0，
    但分词、排除词、关键词覆盖门槛和排序仍全部由统一引擎执行。
    """

    if not evidence:
        return ()
    passages = tuple(result.passage for result in evidence)
    engine = RetrievalEngine(
        passages,
        min_score=0.0,
        min_coverage=min_coverage,
    )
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
        return EvidencePlan(
            scope="conflict",
            evidence=(),
            conflict_group=group,
            organization_id=current.organization.id,
            exhibit_id=current.exhibit.id,
            content_version_id=current.version.id,
        )

    matched = _search(
        build_reviewed_evidence(current, question.mode),
        question.question,
        min_coverage=DIRECT_MIN_COVERAGE,
    )
    if matched:
        return EvidencePlan(
            scope="exhibit",
            evidence=matched,
            organization_id=current.organization.id,
            exhibit_id=current.exhibit.id,
            content_version_id=current.version.id,
        )

    # 同一展项的其他讲解模式仍然属于当前展项上下文。先在这里兜底，
    # 可以避免当前模式措辞较少时错误跳到其他展项。
    for fallback_mode in MODE_FALLBACK_ORDER.get(question.mode, ()):
        matched = _search(
            build_reviewed_evidence(current, fallback_mode),
            question.question,
            min_coverage=DIRECT_MIN_COVERAGE,
        )
        if matched:
            return EvidencePlan(
                scope="exhibit",
                evidence=matched,
                organization_id=current.organization.id,
                exhibit_id=current.exhibit.id,
                content_version_id=current.version.id,
            )

    other_views: list[PublishedExhibitView] = []
    collection_evidence: list[SearchResult] = []
    for slug in _other_published_slugs(db, current.organization.id, current.exhibit.id):
        try:
            view = get_published_exhibit(db, question.org_slug, slug)
        except LookupError:
            continue
        other_views.append(view)
        collection_evidence.extend(build_reviewed_evidence(view, question.mode))

    matched = _search(
        collection_evidence,
        question.question,
        min_coverage=FALLBACK_MIN_COVERAGE,
    )
    if matched:
        has_conflict, group = _conflict_for_evidence(
            db, current.organization.id, matched
        )
        if has_conflict:
            if group is None:
                return EvidencePlan(scope="unavailable", evidence=())
            return EvidencePlan(
                scope="conflict",
                evidence=(),
                conflict_group=group,
                organization_id=current.organization.id,
                exhibit_id=current.exhibit.id,
                content_version_id=current.version.id,
            )
        return EvidencePlan(
            scope="collection",
            evidence=matched,
            organization_id=current.organization.id,
            exhibit_id=current.exhibit.id,
            content_version_id=current.version.id,
        )

    broader_collection: list[SearchResult] = []
    for view in other_views:
        for fallback_mode in ("public", "student", "advanced", "teacher"):
            if fallback_mode == question.mode:
                continue
            broader_collection.extend(build_reviewed_evidence(view, fallback_mode))

    matched = _search(
        broader_collection,
        question.question,
        min_coverage=FALLBACK_MIN_COVERAGE,
    )
    if matched:
        has_conflict, group = _conflict_for_evidence(
            db, current.organization.id, matched
        )
        if has_conflict:
            if group is None:
                return EvidencePlan(scope="unavailable", evidence=())
            return EvidencePlan(
                scope="conflict",
                evidence=(),
                conflict_group=group,
                organization_id=current.organization.id,
                exhibit_id=current.exhibit.id,
                content_version_id=current.version.id,
            )
        return EvidencePlan(
            scope="collection",
            evidence=matched,
            organization_id=current.organization.id,
            exhibit_id=current.exhibit.id,
            content_version_id=current.version.id,
        )
    return EvidencePlan(
        scope="unavailable",
        evidence=(),
        organization_id=current.organization.id,
        exhibit_id=current.exhibit.id,
        content_version_id=current.version.id,
    )


def _increment_counter(
    db: Session,
    organization_id: str,
    *,
    ai_calls: int = 0,
    retrieval_calls: int = 0,
    no_result_count: int = 0,
    evidence_miss_count: int = 0,
    model_no_result_count: int = 0,
) -> None:
    increment_usage_counter(
        db,
        organization_id,
        ai_calls=ai_calls,
        retrieval_calls=retrieval_calls,
        no_result_count=no_result_count,
        evidence_miss_count=evidence_miss_count,
        model_no_result_count=model_no_result_count,
    )


def _answer_record(
    db: Session,
    organization_id: str,
    exhibit_id: str,
    content_version_id: str,
    mode: str,
    scope: str,
    question: str,
    answer: str,
    citations: tuple[str, ...],
    evidence: tuple[SearchResult, ...],
    model_id: str,
) -> AnswerRecord:
    record = AnswerRecord(
        organization_id=organization_id,
        exhibit_id=exhibit_id,
        content_version_id=content_version_id,
        mode=mode,
        retrieval_scope=scope,
        status="answered",
        question_json={"text": question},
        answer_json={"text": answer, "citations": list(citations)},
        evidence_json=[
            {
                "id": result.passage.id,
                "document_id": result.passage.document_id,
                "title": result.passage.title,
                "category": result.passage.category,
                "text": result.passage.text,
                "source_ids": list(result.passage.source_ids),
            }
            for result in evidence
        ],
        model_id=model_id,
        prompt_version="exhibition-v2",
        expires_at=utcnow() + timedelta(hours=24),
    )
    db.add(record)
    db.flush()
    return record


def _public_answer(
    status: str,
    scope: str,
    evidence: tuple[SearchResult, ...],
    message: str,
    *,
    answer: str | None = None,
    answer_id: str | None = None,
    citation_ids: tuple[str, ...] = (),
    conflict_group: ConflictGroup | None = None,
) -> PublicAnswer:
    return PublicAnswer(
        status=status,
        scope=scope,
        answer=answer,
        answer_id=answer_id,
        citation_ids=citation_ids,
        evidence=evidence,
        conflict_group=conflict_group,
        message=message,
    )


def answer_public_question(
    db: Session,
    question: VisitorQuestion,
    model: ChatModel | None,
    quota: QuotaGate | None = None,
    anonymous_ai_gate: Callable[[], None] | None = None,
) -> PublicAnswer:
    """按证据计划生成公开回答，并记录短期快照与匿名用量。"""

    question_text = question.question.strip()
    if OUT_OF_SCOPE_PATTERN.search(question_text):
        return _public_answer(
            "moderation_blocked",
            "unavailable",
            (),
            "该问题不在本展馆可公开讲解的范围内。",
        )

    plan = plan_evidence(db, question)
    # 每次进入证据规划后只累计一次检索，之后各分支不再重复增加。
    if plan.organization_id:
        _increment_counter(
            db,
            plan.organization_id,
            retrieval_calls=1,
            no_result_count=int(plan.scope == "unavailable"),
            evidence_miss_count=int(plan.scope == "unavailable"),
        )
        db.commit()

    if plan.scope == "conflict":
        return _public_answer(
            "conflict",
            plan.scope,
            plan.evidence,
            "该问题涉及审核员标记的相互冲突来源，请查看双方资料。",
            conflict_group=plan.conflict_group,
        )
    if plan.scope == "unavailable" or not plan.evidence:
        return _public_answer(
            "insufficient_evidence",
            plan.scope,
            plan.evidence,
            "该展项资料暂未覆盖此问题，可尝试推荐问题或换一种问法。",
        )

    if model is None:
        return _public_answer(
            "model_unavailable",
            plan.scope,
            plan.evidence,
            "AI 讲解暂时不可用，请先阅读下方已审核的展项资料。",
        )

    gate = quota or _AllowAllQuota()
    reservation = gate.reserve_ai_call(db, plan.organization_id or "")
    if reservation is None:
        return _public_answer(
            "quota_exhausted",
            plan.scope,
            plan.evidence,
            "本日 AI 讲解次数已用完，已审核的原文内容仍可继续阅读。",
        )

    quota_finalized = False

    def consume_reservation() -> None:
        nonlocal quota_finalized
        reservation.consume()
        quota_finalized = True

    def release_reservation() -> None:
        nonlocal quota_finalized
        if quota_finalized:
            return
        db.rollback()
        try:
            reservation.release()
        except Exception:
            # A concurrent reconciliation may have released the same durable row.
            db.rollback()
            reservation.release()
        quota_finalized = True

    try:
        # 只有证据充足、模型对象存在且额度已成功预留后，才消耗匿名 AI 次数。
        if anonymous_ai_gate is not None:
            anonymous_ai_gate()
        result = QAService(model).answer(question_text, plan.evidence)
    except ModelRequestError:
        release_reservation()
        return _public_answer(
            "model_unavailable",
            plan.scope,
            plan.evidence,
            "AI 讲解暂时不可用，已保留本次检索到的资料，请稍后重试。",
        )
    except ModelNotConfigured:
        release_reservation()
        return _public_answer(
            "model_unavailable",
            plan.scope,
            plan.evidence,
            "AI 讲解尚未配置，请阅读下方已审核资料。",
        )
    except Exception:
        release_reservation()
        raise

    def finish_model_call(*, no_result: bool = False):
        """模型完成响应后消耗一次额度；额度预留本身已计入 AI 调用次数。"""

        consume_reservation()
        if plan.organization_id:
            _increment_counter(
                db,
                plan.organization_id,
                ai_calls=1,
                no_result_count=int(no_result),
                model_no_result_count=int(no_result),
            )
            db.commit()
    try:
        if result.status == "unverified":
            finish_model_call()
            return _public_answer(
                "unverified", plan.scope, plan.evidence, result.message
            )

        if result.status == "insufficient_evidence" or result.answer is None:
            finish_model_call(no_result=True)
            return _public_answer(
                "insufficient_evidence", plan.scope, plan.evidence, result.message
            )

        max_chars = MODE_MAX_CHARS.get(question.mode, 500)
        if len(result.answer) > max_chars:
            finish_model_call()
            return _public_answer(
                "unverified",
                plan.scope,
                plan.evidence,
                "模型回答超过当前讲解模式的篇幅限制，已隐藏，请查看原文证据。",
            )

        if plan.organization_id:
            if not plan.exhibit_id or not plan.content_version_id:
                raise ValueError("证据计划缺少请求展项或当前发布版本")
            record = _answer_record(
                db,
                plan.organization_id,
                plan.exhibit_id,
                plan.content_version_id,
                question.mode,
                plan.scope,
                question_text,
                result.answer,
                result.citation_ids,
                plan.evidence,
                getattr(model, "model", "mock"),
            )
            finish_model_call()
            return _public_answer(
                "answered",
                plan.scope,
                plan.evidence,
                result.message,
                answer=result.answer,
                answer_id=record.id,
                citation_ids=result.citation_ids,
            )
        finish_model_call()
        return _public_answer(
            "answered",
            plan.scope,
            plan.evidence,
            result.message,
            answer=result.answer,
            answer_id=str(uuid4()),
            citation_ids=result.citation_ids,
        )
    except Exception:
        release_reservation()
        raise
