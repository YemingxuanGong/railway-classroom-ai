from datetime import timedelta
import subprocess
import sys

import pytest
from sqlalchemy.exc import IntegrityError

from app.platform.models import (
    ContentVersion,
    Exhibition,
    Exhibit,
    Organization,
    Zone,
    utcnow,
)
from app.platform.public_models import (
    AnswerRecord,
    AnonymousThrottle,
    Feedback,
    UsageCounter,
)


def _seed_exhibit_tree(db_session):
    organization = Organization(slug="org-1", name="机构 1")
    db_session.add(organization)
    db_session.flush()
    exhibition = Exhibition(organization_id=organization.id, slug="exhibition-1", title="测试展")
    db_session.add(exhibition)
    db_session.flush()
    zone = Zone(
        organization_id=organization.id,
        exhibition_id=exhibition.id,
        slug="zone-1",
        title="测试展区",
    )
    db_session.add(zone)
    db_session.flush()
    exhibit = Exhibit(organization_id=organization.id, zone_id=zone.id, slug="exhibit-1", title="测试展项")
    db_session.add(exhibit)
    db_session.flush()
    version = ContentVersion(
        organization_id=organization.id,
        exhibit_id=exhibit.id,
        version_number=1,
        state="published",
        body_json={"public": {"title": "讲解", "body": "正文", "suggested_questions": []}},
        contains_ai_draft=False,
        created_by="user-1",
    )
    db_session.add(version)
    db_session.flush()
    exhibit.published_version_id = version.id
    exhibit.latest_version_id = version.id
    db_session.commit()
    return organization, exhibit, version


def test_public_models_import_from_fresh_process():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import app.platform.public_models; "
                "import app.platform.models; "
                "import app.platform.db"
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_answer_feedback_usage_and_throttle_round_trip(db_session):
    organization, exhibit, version = _seed_exhibit_tree(db_session)
    answer = AnswerRecord(
        organization_id=organization.id,
        exhibit_id=exhibit.id,
        content_version_id=version.id,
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
        organization_id=organization.id,
        exhibit_id=exhibit.id,
        content_version_id=version.id,
        feedback_type="helpful",
        comment="很清楚",
        process_status="open",
        expires_at=utcnow() + timedelta(days=90),
    )
    usage = UsageCounter(organization_id=organization.id, usage_date="2026-12-27")
    throttle = AnonymousThrottle(key_hash="hash-1", window_start=utcnow(), count=1)
    db_session.add_all([feedback, usage, throttle])
    db_session.commit()

    assert db_session.get(AnswerRecord, answer.id).retrieval_scope == "exhibit"
    assert db_session.get(Feedback, feedback.id).feedback_type == "helpful"
    assert db_session.get(UsageCounter, usage.id).ai_calls == 0
    assert db_session.get(AnonymousThrottle, throttle.id).count == 1


def test_answer_requires_existing_organization_exhibit_and_version(db_session):
    answer = AnswerRecord(
        organization_id="missing-org",
        exhibit_id="missing-exhibit",
        content_version_id="missing-version",
        mode="public",
        retrieval_scope="exhibit",
        status="answered",
        question_json={"text": "问题"},
        answer_json={"text": "答案"},
        evidence_json=[],
        model_id="deepseek-flash",
        prompt_version="v1",
        expires_at=utcnow() + timedelta(hours=24),
    )
    db_session.add(answer)

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_feedback_requires_existing_answer(db_session):
    feedback = Feedback(
        answer_id="missing-answer",
        organization_id="missing-org",
        exhibit_id="missing-exhibit",
        content_version_id="missing-version",
        feedback_type="helpful",
        comment="",
        process_status="open",
        expires_at=utcnow() + timedelta(days=90),
    )
    db_session.add(feedback)

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_usage_counter_unique_per_organization_and_date(db_session):
    organization, _, _ = _seed_exhibit_tree(db_session)
    db_session.add(UsageCounter(organization_id=organization.id, usage_date="2026-12-27"))
    db_session.commit()
    db_session.add(UsageCounter(organization_id=organization.id, usage_date="2026-12-27"))

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_anonymous_throttle_unique_per_hash_and_window(db_session):
    window = utcnow()
    db_session.add(AnonymousThrottle(key_hash="hash-1", window_start=window, count=1))
    db_session.commit()
    db_session.add(AnonymousThrottle(key_hash="hash-1", window_start=window, count=1))

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_answer_rejects_exhibit_and_version_from_different_organization(db_session):
    organization_a, exhibit_a, version_a = _seed_exhibit_tree(db_session)

    organization_b = Organization(slug="org-2", name="机构 2")
    db_session.add(organization_b)
    db_session.flush()
    exhibition_b = Exhibition(organization_id=organization_b.id, slug="exhibition-2", title="测试展 2")
    db_session.add(exhibition_b)
    db_session.flush()
    zone_b = Zone(
        organization_id=organization_b.id,
        exhibition_id=exhibition_b.id,
        slug="zone-2",
        title="测试展区 2",
    )
    db_session.add(zone_b)
    db_session.flush()
    exhibit_b = Exhibit(organization_id=organization_b.id, zone_id=zone_b.id, slug="exhibit-2", title="测试展项 2")
    db_session.add(exhibit_b)
    db_session.flush()
    version_b = ContentVersion(
        organization_id=organization_b.id,
        exhibit_id=exhibit_b.id,
        version_number=1,
        state="published",
        body_json={"public": {"title": "讲解 2", "body": "正文 2", "suggested_questions": []}},
        contains_ai_draft=False,
        created_by="user-2",
    )
    db_session.add(version_b)
    db_session.commit()

    cross_org_answer = AnswerRecord(
        organization_id=organization_a.id,
        exhibit_id=exhibit_b.id,
        content_version_id=version_b.id,
        mode="public",
        retrieval_scope="exhibit",
        status="answered",
        question_json={"text": "问题"},
        answer_json={"text": "答案"},
        evidence_json=[],
        model_id="deepseek-flash",
        prompt_version="v1",
        expires_at=utcnow() + timedelta(hours=24),
    )
    db_session.add(cross_org_answer)

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_feedback_rejects_answer_from_different_organization(db_session):
    organization, exhibit, version = _seed_exhibit_tree(db_session)
    answer = AnswerRecord(
        organization_id=organization.id,
        exhibit_id=exhibit.id,
        content_version_id=version.id,
        mode="public",
        retrieval_scope="exhibit",
        status="answered",
        question_json={"text": "问题"},
        answer_json={"text": "答案"},
        evidence_json=[],
        model_id="deepseek-flash",
        prompt_version="v1",
        expires_at=utcnow() + timedelta(hours=24),
    )
    db_session.add(answer)
    db_session.flush()

    other_organization = Organization(slug="org-3", name="机构 3")
    db_session.add(other_organization)
    db_session.commit()

    cross_org_feedback = Feedback(
        answer_id=answer.id,
        organization_id=other_organization.id,
        exhibit_id=exhibit.id,
        content_version_id=version.id,
        feedback_type="helpful",
        comment="",
        process_status="open",
        expires_at=utcnow() + timedelta(days=90),
    )
    db_session.add(cross_org_feedback)

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_answer_rejects_exhibit_and_version_from_same_org_but_different_exhibit(db_session):
    organization, exhibit_a, _version_a = _seed_exhibit_tree(db_session)
    exhibition = db_session.query(Exhibition).filter_by(organization_id=organization.id).one()
    zone_b = Zone(
        organization_id=organization.id,
        exhibition_id=exhibition.id,
        slug="zone-b",
        title="测试展区 B",
    )
    db_session.add(zone_b)
    db_session.flush()
    exhibit_b = Exhibit(organization_id=organization.id, zone_id=zone_b.id, slug="exhibit-b", title="测试展项 B")
    db_session.add(exhibit_b)
    db_session.flush()
    version_b = ContentVersion(
        organization_id=organization.id,
        exhibit_id=exhibit_b.id,
        version_number=1,
        state="published",
        body_json={"public": {"title": "讲解 B", "body": "正文 B", "suggested_questions": []}},
        contains_ai_draft=False,
        created_by="user-1",
    )
    db_session.add(version_b)
    db_session.commit()

    answer = AnswerRecord(
        organization_id=organization.id,
        exhibit_id=exhibit_a.id,
        content_version_id=version_b.id,
        mode="public",
        retrieval_scope="exhibit",
        status="answered",
        question_json={"text": "问题"},
        answer_json={"text": "答案"},
        evidence_json=[],
        model_id="deepseek-flash",
        prompt_version="v1",
        expires_at=utcnow() + timedelta(hours=24),
    )
    db_session.add(answer)

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_feedback_rejects_mismatched_exhibit_or_version_from_answer(db_session):
    organization, exhibit_a, version_a = _seed_exhibit_tree(db_session)
    answer = AnswerRecord(
        organization_id=organization.id,
        exhibit_id=exhibit_a.id,
        content_version_id=version_a.id,
        mode="public",
        retrieval_scope="exhibit",
        status="answered",
        question_json={"text": "问题"},
        answer_json={"text": "答案"},
        evidence_json=[],
        model_id="deepseek-flash",
        prompt_version="v1",
        expires_at=utcnow() + timedelta(hours=24),
    )
    db_session.add(answer)
    db_session.flush()

    exhibition = db_session.query(Exhibition).filter_by(organization_id=organization.id).one()
    zone_b = Zone(
        organization_id=organization.id,
        exhibition_id=exhibition.id,
        slug="zone-c",
        title="测试展区 C",
    )
    db_session.add(zone_b)
    db_session.flush()
    exhibit_b = Exhibit(organization_id=organization.id, zone_id=zone_b.id, slug="exhibit-c", title="测试展项 C")
    db_session.add(exhibit_b)
    db_session.flush()
    version_b = ContentVersion(
        organization_id=organization.id,
        exhibit_id=exhibit_b.id,
        version_number=1,
        state="published",
        body_json={"public": {"title": "讲解 C", "body": "正文 C", "suggested_questions": []}},
        contains_ai_draft=False,
        created_by="user-1",
    )
    db_session.add(version_b)
    db_session.commit()

    feedback = Feedback(
        answer_id=answer.id,
        organization_id=organization.id,
        exhibit_id=exhibit_b.id,
        content_version_id=version_b.id,
        feedback_type="helpful",
        comment="",
        process_status="open",
        expires_at=utcnow() + timedelta(days=90),
    )
    db_session.add(feedback)

    with pytest.raises(IntegrityError):
        db_session.commit()
