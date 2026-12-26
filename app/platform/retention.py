"""公开问答与反馈快照的保存期限处理。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.platform.models import utcnow
from app.platform.public_models import AnswerRecord, Feedback


@dataclass(frozen=True, slots=True)
class RetentionResult:
    redacted_answers: int
    deleted_feedback: int


def _as_aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def purge_expired_public_data(db: Session, *, now: datetime | None = None) -> RetentionResult:
    """删除过期反馈并脱敏过期回答；反馈独立快照不受回答脱敏影响。"""

    current = now or utcnow()
    deleted_feedback = 0
    for feedback in db.query(Feedback).all():
        if _as_aware(feedback.expires_at) <= current:
            db.delete(feedback)
            deleted_feedback += 1

    redacted_answers = 0
    for answer in db.query(AnswerRecord).all():
        already_redacted = (
            answer.status == "expired"
            and not answer.question_json
            and not answer.answer_json
            and not answer.evidence_json
        )
        if _as_aware(answer.expires_at) <= current and not already_redacted:
            answer.question_json = {}
            answer.answer_json = {}
            answer.evidence_json = []
            answer.status = "expired"
            redacted_answers += 1

    db.commit()
    return RetentionResult(
        redacted_answers=redacted_answers,
        deleted_feedback=deleted_feedback,
    )
