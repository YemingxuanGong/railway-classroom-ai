"""真实 PostgreSQL 上的原子计数和并发额度预留集成测试。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier
import os

import pytest
from sqlalchemy.orm import sessionmaker

from app.platform.db import Base, create_database_engine
from app.platform.models import Exhibit, Exhibition, Organization, Zone
from app.platform.public_models import PlatformMonthlyUsage, UsageCounter
from app.platform.quota import _insert_or_bump, reserve_ai_call
from app.platform.stats_models import (
    ExhibitUsageCounter,
    FeedbackTypeDailyCounter,
)
from app.platform.stats_service import (
    increment_exhibit_visit,
    increment_feedback_type_counter,
    increment_mode_usage,
)


TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")

pytestmark = [
    pytest.mark.skipif(
        not TEST_DATABASE_URL,
        reason="需要 TEST_DATABASE_URL 指向可用的 PostgreSQL 测试数据库",
    )
]


@pytest.fixture
def postgres_engine():
    engine = create_database_engine(TEST_DATABASE_URL)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_postgres_atomic_upsert_counts_concurrent_increments(postgres_engine, monkeypatch):
    monkeypatch.setenv("PLATFORM_MONTHLY_BUDGET_CENTS", "1000000")
    session_factory = sessionmaker(bind=postgres_engine, expire_on_commit=False)
    month = "2026-12"
    concurrency = 8
    barrier = Barrier(concurrency)

    def increment_once() -> None:
        with session_factory() as session:
            barrier.wait(timeout=10)
            _insert_or_bump(
                session,
                PlatformMonthlyUsage,
                {"usage_month": month},
                "ai_calls",
                ["usage_month"],
            )
            session.commit()

    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        list(executor.map(lambda _: increment_once(), range(concurrency)))

    with session_factory() as session:
        usage = session.query(PlatformMonthlyUsage).filter_by(usage_month=month).one()
        assert usage.ai_calls == concurrency


def test_postgres_concurrent_reservations_do_not_exceed_org_daily_cap(
    postgres_engine,
    monkeypatch,
):
    monkeypatch.setenv("PLATFORM_MONTHLY_BUDGET_CENTS", "1000000")
    session_factory = sessionmaker(bind=postgres_engine, expire_on_commit=False)

    with session_factory() as session:
        organization = Organization(
            slug="postgres-concurrency",
            name="PostgreSQL 并发额度测试机构",
            daily_ai_quota=1,
            monthly_budget_cents=1000,
            license_status="pilot",
        )
        session.add(organization)
        session.commit()
        organization_id = organization.id

    concurrency = 8
    barrier = Barrier(concurrency)

    def reserve_once():
        with session_factory() as session:
            barrier.wait(timeout=10)
            return reserve_ai_call(
                session,
                organization_id,
                now=datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc),
            )

    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        reservations = list(executor.map(lambda _: reserve_once(), range(concurrency)))

    assert sum(reservation is not None for reservation in reservations) == 1
    with session_factory() as session:
        counter = (
            session.query(UsageCounter)
            .filter_by(organization_id=organization_id, usage_date="2026-12-27")
            .one()
        )
        assert counter.ai_quota_used == 1


def test_postgres_anonymous_stats_upserts_are_atomic(postgres_engine):
    session_factory = sessionmaker(bind=postgres_engine, expire_on_commit=False)
    with session_factory() as session:
        organization = Organization(
            slug="postgres-stats",
            name="PostgreSQL 匿名统计测试机构",
        )
        session.add(organization)
        session.flush()
        exhibition = Exhibition(
            organization_id=organization.id,
            slug="stats-hall",
            title="统计测试展馆",
        )
        session.add(exhibition)
        session.flush()
        zone = Zone(
            organization_id=organization.id,
            exhibition_id=exhibition.id,
            slug="stats-zone",
            title="统计测试展区",
        )
        session.add(zone)
        session.flush()
        exhibit = Exhibit(
            organization_id=organization.id,
            zone_id=zone.id,
            slug="stats-exhibit",
            title="统计测试展项",
        )
        session.add(exhibit)
        session.commit()
        organization_id = organization.id
        exhibit_id = exhibit.id

    concurrency = 8
    barrier = Barrier(concurrency)
    moment = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)

    def increment_once(index: int) -> None:
        with session_factory() as session:
            barrier.wait(timeout=10)
            increment_exhibit_visit(
                session,
                organization_id,
                exhibit_id,
                now=moment,
            )
            increment_mode_usage(
                session,
                organization_id,
                exhibit_id,
                "public" if index % 2 == 0 else "student",
                now=moment,
            )
            increment_feedback_type_counter(
                session,
                organization_id,
                "helpful",
                now=moment,
            )
            session.commit()

    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        list(executor.map(increment_once, range(concurrency)))

    with session_factory() as session:
        usage = session.query(ExhibitUsageCounter).one()
        assert usage.visits == concurrency
        assert usage.mode_public == concurrency // 2
        assert usage.mode_student == concurrency // 2
        assert session.query(FeedbackTypeDailyCounter).one().count == concurrency

