"""匿名问答反馈的创建、查询和处理。"""

from __future__ import annotations

import copy
from datetime import timedelta, timezone
from uuid import uuid4

from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.platform.models import utcnow
from app.platform.public_models import AnswerRecord, Feedback, UsageCounter


ALLOWED_FEEDBACK_TYPES = frozenset({"helpful", "content_error", "unresolved"})
ALLOWED_PROCESS_STATUSES = frozenset({"open", "processed", "dismissed"})
MAX_COMMENT_LENGTH = 300


class FeedbackTargetNotFound(LookupError):
    """回答不存在或已超过允许反馈的 24 小时。"""


def _as_aware(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _increment_feedback_counter(db: Session, organization_id: str) -> None:
    usage_date = utcnow().date().isoformat()
    values = {
        "id": str(uuid4()),
        "organization_id": organization_id,
        "usage_date": usage_date,
        "ai_calls": 0,
        "retrieval_calls": 0,
        "no_result_count": 0,
        "feedback_count": 1,
    }
    dialect_name = db.get_bind().dialect.name
    if dialect_name == "postgresql":
        statement = postgresql_insert(UsageCounter).values(**values)
    elif dialect_name == "sqlite":
        statement = sqlite_insert(UsageCounter).values(**values)
    else:
        raise RuntimeError(f"不支持的使用量数据库方言：{dialect_name}")

    db.execute(
        statement.on_conflict_do_update(
            index_elements=[UsageCounter.organization_id, UsageCounter.usage_date],
            set_={"feedback_count": UsageCounter.feedback_count + 1},
        )
    )


def create_feedback(
    db: Session,
    answer_id: str,
    feedback_type: str,
    comment: str | None = None,
) -> Feedback:
    """创建匿名反馈；不保存访客标识，也不修改已发布的展项版本。"""

    normalized_type = (feedback_type or "").strip()
    if normalized_type not in ALLOWED_FEEDBACK_TYPES:
        raise ValueError("反馈类型必须是 helpful、content_error 或 unresolved")

    normalized_comment = (comment or "").strip() or None
    if normalized_comment is not None and len(normalized_comment) > MAX_COMMENT_LENGTH:
        raise ValueError("反馈意见不能超过 300 个字符")

    answer = db.get(AnswerRecord, answer_id)
    now = utcnow()
    if answer is None or _as_aware(answer.expires_at) <= now:
        raise FeedbackTargetNotFound("回答不存在或已超过可反馈时间")

    feedback = Feedback(
        answer_id=answer.id,
        organization_id=answer.organization_id,
        exhibit_id=answer.exhibit_id,
        content_version_id=answer.content_version_id,
        mode=answer.mode,
        retrieval_scope=answer.retrieval_scope,
        question_json=copy.deepcopy(answer.question_json or {}),
        answer_json=copy.deepcopy(answer.answer_json or {}),
        evidence_json=copy.deepcopy(answer.evidence_json or []),
        model_id=answer.model_id,
        prompt_version=answer.prompt_version,
        feedback_type=normalized_type,
        comment=normalized_comment,
        process_status="open",
        created_at=now,
        expires_at=now + timedelta(days=90),
    )
    db.add(feedback)
    _increment_feedback_counter(db, answer.organization_id)
    db.commit()
    return feedback


def list_feedback(
    db: Session,
    organization_id: str,
    *,
    answer_id: str | None = None,
    exhibit_id: str | None = None,
    content_version_id: str | None = None,
    feedback_type: str | None = None,
    process_status: str | None = None,
) -> list[Feedback]:
    """按机构隔离查询反馈，供后续管理员工作台使用。"""

    query = db.query(Feedback).filter(Feedback.organization_id == organization_id)
    if answer_id is not None:
        query = query.filter(Feedback.answer_id == answer_id)
    if exhibit_id is not None:
        query = query.filter(Feedback.exhibit_id == exhibit_id)
    if content_version_id is not None:
        query = query.filter(Feedback.content_version_id == content_version_id)
    if feedback_type is not None:
        query = query.filter(Feedback.feedback_type == feedback_type)
    if process_status is not None:
        query = query.filter(Feedback.process_status == process_status)
    return query.order_by(Feedback.created_at.desc(), Feedback.id).all()


def set_feedback_status(
    db: Session,
    organization_id: str,
    feedback_id: str,
    process_status: str,
) -> Feedback:
    """更新本机构反馈的处理状态，不触碰内容版本。"""

    if process_status not in ALLOWED_PROCESS_STATUSES:
        raise ValueError("未知的反馈处理状态")
    feedback = (
        db.query(Feedback)
        .filter_by(id=feedback_id, organization_id=organization_id)
        .one_or_none()
    )
    if feedback is None:
        raise FeedbackTargetNotFound("反馈不存在")
    feedback.process_status = process_status
    db.commit()
    return feedback
