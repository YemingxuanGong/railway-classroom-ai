"""公开问答与反馈快照的保存期限处理。"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.platform.db import SessionLocal
from app.platform.models import utcnow
from app.platform.public_models import AnswerRecord, Feedback
from app.platform.quota import reconcile_stale_quota_reservations


logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RetentionResult:
    redacted_answers: int
    deleted_feedback: int
    released_quota_reservations: int = 0


def _as_aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def purge_expired_public_data(db: Session, *, now: datetime | None = None) -> RetentionResult:
    """删除过期反馈并脱敏过期回答；反馈独立快照不受回答脱敏影响。"""

    current = now or utcnow()
    released_quota_reservations = reconcile_stale_quota_reservations(
        db, now=current
    )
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
        released_quota_reservations=released_quota_reservations,
    )


def run_retention_once(
    session_factory: Callable[[], Session] = SessionLocal,
) -> RetentionResult:
    """用一个短会话执行一轮保存期限清理。"""

    with session_factory() as session:
        return purge_expired_public_data(session)


async def run_retention_safely(
    purge_once: Callable[[], RetentionResult] = run_retention_once,
) -> RetentionResult | None:
    """在线程中清理，失败只记录异常类型，不输出潜在敏感错误内容。"""

    try:
        return await asyncio.to_thread(purge_once)
    except Exception as exc:
        logger.error("公开数据保存期限清理失败（%s）", type(exc).__name__)
        return None


async def periodic_retention_loop(
    stop_event: asyncio.Event,
    *,
    interval_seconds: float = 3600,
    purge_once: Callable[[], RetentionResult] = run_retention_once,
) -> None:
    """按固定间隔串行执行清理，并在关闭事件触发后立即退出。"""

    if interval_seconds <= 0:
        raise ValueError("清理间隔必须大于 0")
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
        except TimeoutError:
            pass
        if stop_event.is_set():
            break
        await run_retention_safely(purge_once)
