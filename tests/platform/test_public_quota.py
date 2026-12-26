from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import sessionmaker

from app.platform.models import Organization
from app.platform.public_models import PlatformMonthlyUsage
from app.platform.quota import (
    AI_CALL_BUDGET_CENTS,
    IdentitySecretMissing,
    PublicIdentity,
    QuotaExceeded,
    _insert_or_bump,
    check_public_rate,
    reserve_ai_call,
)


@pytest.fixture
def identity_secret(monkeypatch):
    monkeypatch.setenv("ANONYMOUS_IDENTITY_SECRET", "test-secret-rotate-me")


def make_org(db, *, daily=5, monthly_cents=1000, status="pilot", expires=None):
    org = Organization(
        slug=f"org-{len(db.query(Organization).all()) + 1}",
        name="额度测试机构",
        daily_ai_quota=daily,
        monthly_budget_cents=monthly_cents,
        license_status=status,
        expires_at=expires,
    )
    db.add(org)
    db.commit()
    return org


def test_identity_is_keyed_hmac_that_rotates_daily(identity_secret):
    base = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    first = PublicIdentity.from_parts("192.0.2.1", "pytest-agent", now=base)
    same_day = PublicIdentity.from_parts("192.0.2.1", "pytest-agent", now=base)
    next_day = PublicIdentity.from_parts(
        "192.0.2.1", "pytest-agent", now=base + timedelta(days=1)
    )

    assert first == same_day
    assert first != next_day
    assert len(first) == 64


def test_identity_requires_secret(monkeypatch):
    monkeypatch.delenv("ANONYMOUS_IDENTITY_SECRET", raising=False)
    with pytest.raises(IdentitySecretMissing):
        PublicIdentity.from_parts("192.0.2.1", "pytest-agent")


def test_sixth_anonymous_ai_call_is_blocked(identity_secret, db_session):
    base = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    identity = PublicIdentity.from_parts("192.0.2.1", "pytest-agent", now=base)

    for _ in range(5):
        check_public_rate(db_session, identity, "ai", now=base)
    with pytest.raises(QuotaExceeded):
        check_public_rate(db_session, identity, "ai", now=base)


def test_minute_and_day_limits_are_independent(identity_secret, db_session):
    base = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    identity = PublicIdentity.from_parts("192.0.2.2", "pytest-agent", now=base)

    for _ in range(5):
        check_public_rate(db_session, identity, "ai", now=base)
    with pytest.raises(QuotaExceeded):
        check_public_rate(db_session, identity, "ai", now=base)

    # 同一日期的下一分钟：分钟窗口放开，但每日 5 次仍耗尽。
    next_minute = base + timedelta(minutes=1)
    with pytest.raises(QuotaExceeded):
        check_public_rate(db_session, identity, "ai", now=next_minute)


def test_retrieval_minute_limit_is_enforced(identity_secret, db_session):
    base = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    identity = PublicIdentity.from_parts("192.0.2.3", "pytest-agent", now=base)

    for _ in range(30):
        check_public_rate(db_session, identity, "retrieval", now=base)
    with pytest.raises(QuotaExceeded):
        check_public_rate(db_session, identity, "retrieval", now=base)


def test_org_daily_ai_quota_is_enforced_and_released(db_session):
    org = make_org(db_session, daily=2)

    first = reserve_ai_call(db_session, org.id)
    second = reserve_ai_call(db_session, org.id)
    assert first is not None
    assert second is not None
    assert reserve_ai_call(db_session, org.id) is None

    first.release()
    assert reserve_ai_call(db_session, org.id) is not None


def test_org_monthly_budget_is_enforced(db_session):
    org = make_org(db_session, daily=10, monthly_cents=20)
    allowed = org.monthly_budget_cents // AI_CALL_BUDGET_CENTS

    for _ in range(allowed):
        assert reserve_ai_call(db_session, org.id) is not None
    assert reserve_ai_call(db_session, org.id) is None


def test_platform_monthly_hard_cap_is_enforced(db_session, monkeypatch):
    monkeypatch.setenv("PLATFORM_MONTHLY_BUDGET_CENTS", "20")
    make_org(db_session, daily=10, monthly_cents=1000)
    make_org(db_session, daily=10, monthly_cents=1000)

    for _ in range(2):
        assert reserve_ai_call(db_session, db_session.query(Organization).first().id) is not None
    assert reserve_ai_call(db_session, db_session.query(Organization).first().id) is None


def test_suspended_or_expired_org_cannot_reserve(db_session):
    suspended = make_org(db_session, status="suspended")
    expired = make_org(
        db_session,
        expires=datetime(2025, 1, 1, tzinfo=timezone.utc),
    )

    assert reserve_ai_call(db_session, suspended.id) is None
    assert reserve_ai_call(db_session, expired.id) is None


def test_atomic_upsert_counts_two_independent_sessions(db_session):
    session_factory = sessionmaker(bind=db_session.bind)
    now = datetime(2026, 12, 27, tzinfo=timezone.utc)
    month = now.strftime("%Y-%m")

    first_session = session_factory()
    second_session = session_factory()
    try:
        _insert_or_bump(
            first_session,
            PlatformMonthlyUsage,
            {"usage_month": month},
            "ai_calls",
            ["usage_month"],
        )
        first_session.commit()
        _insert_or_bump(
            second_session,
            PlatformMonthlyUsage,
            {"usage_month": month},
            "ai_calls",
            ["usage_month"],
        )
        second_session.commit()
    finally:
        first_session.close()
        second_session.close()

    assert db_session.query(PlatformMonthlyUsage).one().ai_calls == 2
