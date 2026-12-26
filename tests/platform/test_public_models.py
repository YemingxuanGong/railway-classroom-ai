from datetime import timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from app.platform.models import utcnow
from app.platform.public_models import (
    AnswerRecord,
    AnonymousThrottle,
    Feedback,
    UsageCounter,
)


def test_answer_feedback_usage_and_throttle_round_trip(db_session):
    answer = AnswerRecord(
        organization_id="org-1",
        exhibit_id="exhibit-1",
        content_version_id="version-1",
        mode="public",
        retrieval_scope="exhibit",
        status="answered",
        question_json={"text": "什么是标准轨距？"},
        answer_json={"text": "1435 毫米"},
        evidence_json=[{"id": "E1", "title": "标准轨距"}],
        model_id="deepseek-flash",
        prompt_version="v1",
        expires_at=utcnow() + timedelta(hours=24),
    )
    db_session.add(answer)
    db_session.flush()

    feedback = Feedback(
        answer_id=answer.id,
        organization_id="org-1",
        exhibit_id="exhibit-1",
        content_version_id="version-1",
        feedback_type="helpful",
        comment="很清楚",
        process_status="open",
        expires_at=utcnow() + timedelta(days=90),
    )
    usage = UsageCounter(organization_id="org-1", usage_date="2026-12-27")
    throttle = AnonymousThrottle(
        key_hash="hash-1",
        window_start=utcnow(),
        count=1,
    )
    db_session.add_all([feedback, usage, throttle])
    db_session.commit()

    assert db_session.get(AnswerRecord, answer.id).retrieval_scope == "exhibit"
    assert db_session.get(Feedback, feedback.id).feedback_type == "helpful"
    assert db_session.get(UsageCounter, usage.id).ai_calls == 0
    assert db_session.get(AnonymousThrottle, throttle.id).count == 1


def test_usage_counter_unique_per_organization_and_date(db_session):
    db_session.add(UsageCounter(organization_id="org-1", usage_date="2026-12-27"))
    db_session.commit()
    db_session.add(UsageCounter(organization_id="org-1", usage_date="2026-12-27"))

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_anonymous_throttle_unique_per_hash_and_window(db_session):
    window = utcnow()
    db_session.add(AnonymousThrottle(key_hash="hash-1", window_start=window, count=1))
    db_session.commit()
    db_session.add(AnonymousThrottle(key_hash="hash-1", window_start=window, count=1))

    with pytest.raises(IntegrityError):
        db_session.commit()
