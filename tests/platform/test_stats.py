from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from threading import Barrier

import pytest
from sqlalchemy.orm import sessionmaker

from app.platform.models import ContentVersion
from app.platform.public_models import UsageCounter
from app.platform.quota import increment_usage_counter
from app.platform.stats_models import ExhibitUsageCounter, FeedbackTypeDailyCounter
from app.platform.stats_service import (
    StatsOrganizationNotFound,
    StatsValidationError,
    get_organization_stats,
    increment_exhibit_visit,
    increment_feedback_type_counter,
    increment_mode_usage,
    resolve_date_range,
)
from app.platform.task_models import TaskOpenCounter, TaskSheet, TaskSheetVersion
from tests.platform.factories import publish_valid_version, seed_org_roles


def _task_open_row(db, fixture, usage_date: str, count: int) -> None:
    sheet = TaskSheet(
        organization_id=fixture.org.id,
        created_by=fixture.owner.id,
        state="active",
    )
    db.add(sheet)
    db.flush()
    version = TaskSheetVersion(
        organization_id=fixture.org.id,
        task_sheet_id=sheet.id,
        version_number=1,
        state="published",
        title="统计测试任务",
        instructions="只读任务",
        age_range="全年龄",
        created_by=fixture.owner.id,
        published_at=datetime(2026, 12, 28, 1, 0, tzinfo=timezone.utc),
    )
    db.add(version)
    db.flush()
    db.add(
        TaskOpenCounter(
            organization_id=fixture.org.id,
            usage_date=usage_date,
            task_sheet_id=sheet.id,
            task_version_id=version.id,
            open_count=count,
        )
    )
    db.flush()


def test_anonymous_counters_increment_atomically_and_keep_modes_separate(db_session):
    fixture = seed_org_roles(db_session, slug="stats-atomic")
    moment = datetime(2026, 12, 28, 8, 30, tzinfo=timezone.utc)

    increment_exhibit_visit(db_session, fixture.org.id, fixture.exhibit.id, now=moment)
    increment_exhibit_visit(db_session, fixture.org.id, fixture.exhibit.id, now=moment)
    increment_mode_usage(
        db_session, fixture.org.id, fixture.exhibit.id, "public", now=moment
    )
    increment_mode_usage(
        db_session, fixture.org.id, fixture.exhibit.id, "student", now=moment
    )
    increment_mode_usage(
        db_session, fixture.org.id, fixture.exhibit.id, "student", now=moment
    )
    db_session.commit()

    row = db_session.query(ExhibitUsageCounter).one()
    assert row.usage_date == "2026-12-28"
    assert row.visits == 2
    assert row.mode_public == 1
    assert row.mode_student == 2
    assert row.mode_advanced == 0
    assert row.mode_teacher == 0

    with pytest.raises(StatsValidationError):
        increment_mode_usage(
            db_session, fixture.org.id, fixture.exhibit.id, "unknown", now=moment
        )


def test_first_count_upsert_is_safe_under_concurrent_increments(db_session):
    fixture = seed_org_roles(db_session, slug="stats-concurrent")
    session_factory = sessionmaker(bind=db_session.bind, expire_on_commit=False)
    barrier = Barrier(2)
    moment = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)

    def increment():
        with session_factory() as session:
            barrier.wait(timeout=5)
            increment_exhibit_visit(
                session, fixture.org.id, fixture.exhibit.id, now=moment
            )
            session.commit()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: increment(), range(2)))

    row = db_session.query(ExhibitUsageCounter).one()
    assert row.visits == 2


def test_organization_date_range_and_feedback_type_queries_are_isolated(db_session):
    first = seed_org_roles(db_session, slug="stats-first")
    second = seed_org_roles(db_session, slug="stats-second")
    publish_valid_version(db_session, first)
    publish_valid_version(db_session, second)
    day_one = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
    day_two = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)

    increment_exhibit_visit(db_session, first.org.id, first.exhibit.id, now=day_one)
    increment_mode_usage(
        db_session, first.org.id, first.exhibit.id, "advanced", now=day_one
    )
    increment_exhibit_visit(db_session, first.org.id, first.exhibit.id, now=day_two)
    increment_exhibit_visit(db_session, second.org.id, second.exhibit.id, now=day_one)
    increment_usage_counter(
        db_session,
        first.org.id,
        ai_calls=3,
        retrieval_calls=2,
        no_result_count=1,
        feedback_count=3,
        now=day_one,
    )
    increment_feedback_type_counter(
        db_session, first.org.id, "helpful", now=day_one
    )
    increment_feedback_type_counter(
        db_session, first.org.id, "helpful", now=day_one
    )
    increment_feedback_type_counter(
        db_session, first.org.id, "content_error", now=day_one
    )
    increment_feedback_type_counter(
        db_session, second.org.id, "unresolved", now=day_one
    )
    _task_open_row(db_session, first, "2026-12-28", 4)
    _task_open_row(db_session, first, "2026-12-29", 1)
    db_session.add(
        ContentVersion(
            organization_id=first.org.id,
            exhibit_id=first.exhibit.id,
            version_number=2,
            state="pending_review",
            body_json={},
            contains_ai_draft=False,
            created_by=first.editor.id,
        )
    )
    db_session.commit()

    one_day = get_organization_stats(
        db_session,
        first.org.id,
        start_date=date(2026, 12, 28),
        end_date=date(2026, 12, 28),
    )
    assert one_day.exhibit_visits == 1
    assert one_day.ai_calls == 3
    assert one_day.retrieval_calls == 2
    assert one_day.no_result_count == 1
    assert one_day.feedback_count == 3
    assert one_day.feedback_types.helpful == 2
    assert one_day.feedback_types.content_error == 1
    assert one_day.feedback_types.unresolved == 0
    assert one_day.task_page_opens == 4
    assert one_day.mode_usage.advanced == 1
    assert one_day.published_versions == 1
    assert one_day.pending_review_versions == 1
    assert len(one_day.exhibits) == 1
    assert one_day.exhibits[0].visits == 1

    two_days = get_organization_stats(
        db_session,
        first.org.id,
        start_date="2026-12-28",
        end_date="2026-12-29",
    )
    assert two_days.exhibit_visits == 2
    assert two_days.task_page_opens == 5
    assert two_days.mode_usage.advanced == 1

    second_org = get_organization_stats(
        db_session,
        second.org.id,
        start_date=date(2026, 12, 28),
        end_date=date(2026, 12, 28),
    )
    assert second_org.exhibit_visits == 1
    assert second_org.feedback_types.unresolved == 1
    assert second_org.feedback_types.helpful == 0
    assert second_org.task_page_opens == 0


def test_stats_range_defaults_validation_and_missing_organization(db_session):
    now = datetime(2026, 12, 28, 23, 30, tzinfo=timezone.utc)
    assert resolve_date_range(now=now) == (date(2026, 11, 29), date(2026, 12, 28))
    assert resolve_date_range(end_date=date(2026, 12, 1), now=now) == (
        date(2026, 11, 2),
        date(2026, 12, 1),
    )

    with pytest.raises(StatsValidationError):
        resolve_date_range("not-a-date", now=now)
    with pytest.raises(StatsValidationError):
        resolve_date_range(date(2026, 12, 29), date(2026, 12, 28), now=now)
    with pytest.raises(StatsValidationError):
        resolve_date_range(date(2025, 1, 1), date(2026, 1, 2), now=now)
    assert resolve_date_range(date(2025, 1, 1), date(2026, 1, 1), now=now) == (
        date(2025, 1, 1),
        date(2026, 1, 1),
    )

    with pytest.raises(StatsOrganizationNotFound):
        get_organization_stats(db_session, "missing-org")


def test_stats_tables_do_not_contain_identity_or_free_text_columns():
    forbidden = {
        "question",
        "answer",
        "comment",
        "email",
        "ip",
        "ip_address",
        "student_name",
        "student_id",
        "score",
        "grade",
        "completion_rate",
        "user_id",
    }
    columns = {
        column.name
        for model in (ExhibitUsageCounter, FeedbackTypeDailyCounter)
        for column in model.__table__.columns
    }
    assert columns.isdisjoint(forbidden)
    assert {
        "organization_id",
        "usage_date",
    } <= columns
