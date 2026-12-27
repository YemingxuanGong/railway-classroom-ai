from datetime import datetime, timedelta, timezone
from threading import Barrier, Lock

import pytest
from starlette.requests import Request
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import sessionmaker

from app.platform.models import Organization
from app.platform.public_models import PlatformMonthlyUsage, UsageCounter
from app.platform.quota import (
    AI_CALL_BUDGET_CENTS,
    IdentitySecretMissing,
    InvalidQuotaReservationTransition,
    MAX_TASK_READ_PER_MINUTE,
    PublicIdentity,
    QuotaExceeded,
    _build_upsert_statement,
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


def test_minute_bucket_resets_when_daily_quota_remains(identity_secret, db_session, monkeypatch):
    import app.platform.quota as quota_module

    monkeypatch.setattr(quota_module, "MAX_AI_PER_MINUTE", 2)
    monkeypatch.setattr(quota_module, "MAX_AI_PER_DAY", 10)
    base = datetime(2026, 12, 27, 10, 0, 10, tzinfo=timezone.utc)
    identity = PublicIdentity.from_parts("192.0.2.20", "pytest-agent", now=base)

    check_public_rate(db_session, identity, "ai", now=base)
    check_public_rate(db_session, identity, "ai", now=base)
    with pytest.raises(QuotaExceeded):
        check_public_rate(db_session, identity, "ai", now=base + timedelta(seconds=5))

    # Same UTC day, next minute: minute bucket resets while daily usage is still below cap.
    check_public_rate(db_session, identity, "ai", now=base + timedelta(minutes=1))


def test_retrieval_minute_limit_is_enforced(identity_secret, db_session):
    base = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    identity = PublicIdentity.from_parts("192.0.2.3", "pytest-agent", now=base)

    for _ in range(30):
        check_public_rate(db_session, identity, "retrieval", now=base)
    with pytest.raises(QuotaExceeded):
        check_public_rate(db_session, identity, "retrieval", now=base)


def test_task_read_minute_limit_is_enforced(identity_secret, db_session):
    base = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    identity = PublicIdentity.from_parts("192.0.2.4", "pytest-agent", now=base)

    for _ in range(MAX_TASK_READ_PER_MINUTE):
        check_public_rate(db_session, identity, "task_read", now=base)
    with pytest.raises(QuotaExceeded):
        check_public_rate(db_session, identity, "task_read", now=base)


def test_task_read_and_retrieval_buckets_do_not_collide(
    identity_secret, db_session, monkeypatch
):
    import app.platform.quota as quota_module

    monkeypatch.setattr(quota_module, "MAX_TASK_READ_PER_MINUTE", 1)
    base = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    identity = PublicIdentity.from_parts("192.0.2.5", "pytest-agent", now=base)

    for _ in range(30):
        check_public_rate(db_session, identity, "retrieval", now=base)
    with pytest.raises(QuotaExceeded):
        check_public_rate(db_session, identity, "retrieval", now=base)
    check_public_rate(db_session, identity, "task_read", now=base)


def test_ai_and_retrieval_minute_buckets_do_not_collide(identity_secret, db_session, monkeypatch):
    import app.platform.quota as quota_module

    monkeypatch.setattr(quota_module, "MAX_AI_PER_MINUTE", 1)
    base = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    identity = PublicIdentity.from_parts("192.0.2.30", "pytest-agent", now=base)

    for _ in range(30):
        check_public_rate(db_session, identity, "retrieval", now=base)
    check_public_rate(db_session, identity, "ai", now=base)


def test_feedback_minute_limit_is_enforced(identity_secret, db_session, monkeypatch):
    import app.platform.quota as quota_module

    monkeypatch.setattr(quota_module, "MAX_FEEDBACK_PER_MINUTE", 2)
    base = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    identity = PublicIdentity.from_parts("192.0.2.31", "pytest-agent", now=base)

    check_public_rate(db_session, identity, "feedback", now=base)
    check_public_rate(db_session, identity, "feedback", now=base)
    with pytest.raises(QuotaExceeded):
        check_public_rate(db_session, identity, "feedback", now=base)


def _request(host: str, forwarded_for: str | None = None):
    headers = [(b"user-agent", b"pytest-agent")]
    if forwarded_for is not None:
        headers.append((b"x-forwarded-for", forwarded_for.encode()))
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": headers,
            "client": (host, 12345),
        }
    )


def test_forwarded_header_is_ignored_unless_proxy_mode_is_enabled(
    identity_secret, monkeypatch
):
    monkeypatch.delenv("TRUST_PROXY_HEADERS", raising=False)
    direct = PublicIdentity.from_parts("10.0.0.5", "pytest-agent")
    spoofed = PublicIdentity.from_request(_request("10.0.0.5", "203.0.113.9"))
    assert spoofed == direct


def test_forwarded_header_uses_rightmost_trusted_hop_and_ignores_spoofed_prefix(
    identity_secret, monkeypatch
):
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    monkeypatch.setenv("TRUST_PROXY_HOPS", "1")
    trusted = PublicIdentity.from_parts("203.0.113.9", "pytest-agent")
    first_spoof = PublicIdentity.from_request(
        _request("10.0.0.5", "198.51.100.77, 203.0.113.9")
    )
    second_spoof = PublicIdentity.from_request(
        _request("10.0.0.5", "192.0.2.99, 203.0.113.9")
    )
    assert first_spoof == trusted
    assert second_spoof == trusted
    monkeypatch.setenv("TRUST_PROXY_HOPS", "2")
    assert PublicIdentity.from_request(
        _request("10.0.0.5", "198.51.100.77, 203.0.113.9, 10.0.0.2")
    ) == trusted
    # Invalid forwarded values fall back to the direct socket address.
    assert PublicIdentity.from_request(_request("10.0.0.5", "not-an-ip")) == PublicIdentity.from_parts(
        "10.0.0.5", "pytest-agent"
    )
def test_org_daily_ai_quota_is_enforced_and_released(db_session):
    org = make_org(db_session, daily=2)

    first = reserve_ai_call(db_session, org.id)
    second = reserve_ai_call(db_session, org.id)
    assert first is not None
    assert second is not None
    assert reserve_ai_call(db_session, org.id) is None

    first.release()
    assert reserve_ai_call(db_session, org.id) is not None


def test_reservation_consume_and_release_are_single_transition(db_session):
    org = make_org(db_session, daily=3, monthly_cents=1000)
    first = reserve_ai_call(db_session, org.id)
    assert first is not None
    first.release()
    first.release()  # duplicate release is a no-op
    assert db_session.query(UsageCounter).filter_by(organization_id=org.id).one().ai_quota_used == 0

    second = reserve_ai_call(db_session, org.id)
    assert second is not None
    second.consume()
    second.consume()  # duplicate consume is a no-op
    with pytest.raises(InvalidQuotaReservationTransition):
        second.release()


def test_org_daily_quota_resets_on_utc_day_rollover(db_session):
    org = make_org(db_session, daily=1, monthly_cents=1000)
    first_day = datetime(2026, 12, 27, 23, 59, tzinfo=timezone.utc)

    assert reserve_ai_call(db_session, org.id, now=first_day) is not None
    assert reserve_ai_call(db_session, org.id, now=first_day) is None
    assert reserve_ai_call(db_session, org.id, now=first_day + timedelta(minutes=2)) is not None


def test_org_monthly_quota_resets_on_month_rollover(db_session):
    org = make_org(db_session, daily=10, monthly_cents=10)
    january = datetime(2026, 1, 31, 23, 59, tzinfo=timezone.utc)

    assert reserve_ai_call(db_session, org.id, now=january) is not None
    assert reserve_ai_call(db_session, org.id, now=january) is None
    assert reserve_ai_call(db_session, org.id, now=january + timedelta(minutes=2)) is not None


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


def test_upsert_compiles_for_sqlite_and_postgresql():
    values = {"usage_month": "2026-12"}
    sqlite_statement = _build_upsert_statement(
        "sqlite", PlatformMonthlyUsage, values, "ai_calls", ["usage_month"]
    )
    postgres_statement = _build_upsert_statement(
        "postgresql", PlatformMonthlyUsage, values, "ai_calls", ["usage_month"]
    )

    assert "ON CONFLICT" in str(sqlite_statement.compile(dialect=sqlite.dialect()))
    assert "ON CONFLICT" in str(postgres_statement.compile(dialect=postgresql.dialect()))


def test_concurrent_reservations_do_not_exceed_org_cap(db_session):
    org = make_org(db_session, daily=1, monthly_cents=1000)
    session_factory = sessionmaker(bind=db_session.bind, expire_on_commit=False)
    barrier = Barrier(2)

    def attempt():
        with session_factory() as session:
            barrier.wait(timeout=5)
            return reserve_ai_call(session, org.id, now=datetime(2026, 12, 27, tzinfo=timezone.utc))

    with __import__("concurrent.futures").futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: attempt(), range(2)))

    assert sum(result is not None for result in results) == 1
    assert db_session.query(UsageCounter).filter_by(organization_id=org.id).one().ai_quota_used == 1


def test_concurrent_reservations_do_not_exceed_platform_cap(db_session, monkeypatch):
    monkeypatch.setenv("PLATFORM_MONTHLY_BUDGET_CENTS", "10")
    first_org = make_org(db_session, daily=10, monthly_cents=1000)
    second_org = make_org(db_session, daily=10, monthly_cents=1000)
    session_factory = sessionmaker(bind=db_session.bind, expire_on_commit=False)
    barrier = Barrier(2)
    results = []
    results_lock = Lock()

    def attempt(org_id):
        with session_factory() as session:
            barrier.wait(timeout=5)
            result = reserve_ai_call(
                session, org_id, now=datetime(2026, 12, 27, tzinfo=timezone.utc)
            )
            with results_lock:
                results.append(result)

    threads = [__import__("threading").Thread(target=attempt, args=(org.id,)) for org in (first_org, second_org)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert all(not thread.is_alive() for thread in threads)
    assert sum(result is not None for result in results) == 1
    assert db_session.query(PlatformMonthlyUsage).one().ai_calls == 1
