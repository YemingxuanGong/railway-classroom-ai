from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
import threading

import pytest
from sqlalchemy.orm import sessionmaker

from app.platform.feedback_service import (
    FeedbackTargetNotFound,
    create_feedback,
    list_feedback,
)
from app.platform.models import (
    ContentVersion,
    Exhibit,
    Exhibition,
    Organization,
    Zone,
    utcnow,
)
from app.platform.public_models import AnswerRecord, Feedback, UsageCounter
from app.platform.db import Base, create_database_engine


def _answer_fixture(db, *, expired=False, slug="demo"):
    organization = Organization(slug=slug, name=f"机构 {slug}")
    db.add(organization)
    db.flush()
    exhibition = Exhibition(
        organization_id=organization.id,
        slug=f"exhibition-{slug}",
        title="测试展",
    )
    db.add(exhibition)
    db.flush()
    zone = Zone(
        organization_id=organization.id,
        exhibition_id=exhibition.id,
        slug=f"zone-{slug}",
        title="测试展区",
    )
    db.add(zone)
    db.flush()
    exhibit = Exhibit(
        organization_id=organization.id,
        zone_id=zone.id,
        slug=f"exhibit-{slug}",
        title="测试展项",
    )
    db.add(exhibit)
    db.flush()
    version = ContentVersion(
        organization_id=organization.id,
        exhibit_id=exhibit.id,
        version_number=1,
        state="published",
        body_json={"public": {"title": "讲解", "body": "已发布内容"}},
        created_by="editor-id",
    )
    db.add(version)
    db.flush()
    exhibit.published_version_id = version.id
    exhibit.latest_version_id = version.id
    created_at = utcnow()
    expires_at = created_at + (-timedelta(hours=1) if expired else timedelta(hours=24))
    answer = AnswerRecord(
        organization_id=organization.id,
        exhibit_id=exhibit.id,
        content_version_id=version.id,
        mode="public",
        retrieval_scope="exhibit",
        status="answered",
        question_json={"text": "问题"},
        answer_json={"text": "回答"},
        evidence_json=[],
        model_id="mock",
        prompt_version="v1",
        created_at=created_at,
        expires_at=expires_at,
    )
    db.add(answer)
    db.commit()
    return organization, exhibit, version, answer


@pytest.mark.parametrize("feedback_type", ["helpful", "content_error", "unresolved"])
def test_create_feedback_accepts_supported_types_and_sets_retention(
    db_session, feedback_type
):
    organization, exhibit, version, answer = _answer_fixture(
        db_session, slug=f"demo-{feedback_type}"
    )

    feedback = create_feedback(db_session, answer.id, feedback_type, " 意见 ")

    assert feedback.answer_id == answer.id
    assert feedback.organization_id == organization.id
    assert feedback.exhibit_id == exhibit.id
    assert feedback.content_version_id == version.id
    assert feedback.feedback_type == feedback_type
    assert feedback.comment == "意见"
    assert feedback.process_status == "open"
    assert feedback.expires_at - feedback.created_at == timedelta(days=90)
    counter = db_session.query(UsageCounter).filter_by(organization_id=organization.id).one()
    assert counter.feedback_count == 1


def test_feedback_rejects_invalid_type_and_comment_longer_than_300(db_session):
    _, _, _, answer = _answer_fixture(db_session)

    with pytest.raises(ValueError, match="反馈类型"):
        create_feedback(db_session, answer.id, "unknown", "")
    with pytest.raises(ValueError, match="300"):
        create_feedback(db_session, answer.id, "helpful", "字" * 301)


def test_feedback_rejects_missing_or_expired_answer_with_same_error(db_session):
    _, _, _, answer = _answer_fixture(db_session, expired=True)

    with pytest.raises(FeedbackTargetNotFound):
        create_feedback(db_session, "missing-answer", "helpful", "")
    with pytest.raises(FeedbackTargetNotFound):
        create_feedback(db_session, answer.id, "helpful", "")


def test_feedback_list_is_organization_scoped_and_filterable(db_session):
    org_a, exhibit_a, version_a, answer_a = _answer_fixture(db_session, slug="a")
    org_b, _, _, answer_b = _answer_fixture(db_session, slug="b")
    feedback_a = create_feedback(db_session, answer_a.id, "content_error", "需核对")
    create_feedback(db_session, answer_b.id, "helpful", "")

    by_org = list_feedback(db_session, org_a.id)
    by_version = list_feedback(
        db_session,
        org_a.id,
        exhibit_id=exhibit_a.id,
        content_version_id=version_a.id,
        feedback_type="content_error",
    )

    assert [item.id for item in by_org] == [feedback_a.id]
    assert [item.id for item in by_version] == [feedback_a.id]
    assert list_feedback(db_session, org_b.id, feedback_type="content_error") == []


def test_feedback_does_not_change_published_content_version(db_session):
    _, _, version, answer = _answer_fixture(db_session)
    before = dict(version.body_json)

    create_feedback(db_session, answer.id, "content_error", "内容有误")

    db_session.refresh(version)
    assert version.body_json == before
    assert version.state == "published"
    assert db_session.query(Feedback).count() == 1


def test_concurrent_first_feedbacks_use_atomic_daily_counter(tmp_path):
    engine = create_database_engine(f"sqlite+pysqlite:///{tmp_path / 'feedback.db'}")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as setup:
        organization, _, _, answer = _answer_fixture(setup, slug="concurrent")
        setup.add(
            UsageCounter(
                organization_id=organization.id,
                usage_date=utcnow().date().isoformat(),
                ai_calls=0,
                retrieval_calls=0,
                no_result_count=0,
                feedback_count=0,
            )
        )
        setup.commit()
        answer_id = answer.id
        organization_id = organization.id

    barrier = threading.Barrier(2)

    def submit(index: int) -> str:
        with Session() as session:
            barrier.wait(timeout=5)
            feedback = create_feedback(
                session,
                answer_id,
                "helpful",
                f"并发反馈 {index}",
            )
            return feedback.id

    with ThreadPoolExecutor(max_workers=2) as executor:
        feedback_ids = list(executor.map(submit, (1, 2)))

    with Session() as verification:
        feedback_rows = verification.query(Feedback).filter_by(
            organization_id=organization_id
        ).all()
        counter = verification.query(UsageCounter).filter_by(
            organization_id=organization_id
        ).one()

    assert len(set(feedback_ids)) == 2
    assert len(feedback_rows) == 2
    assert counter.feedback_count == 2
