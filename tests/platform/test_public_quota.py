import pytest

from app.platform.models import Organization
from app.platform.quota import (
    AI_CALL_BUDGET_CENTS,
    PublicIdentity,
    QuotaExceeded,
    check_public_rate,
    reserve_ai_call,
)


def make_org(db, *, daily=5, monthly_cents=1000):
    org = Organization(
        slug=f"org-{len(db.query(Organization).all()) + 1}",
        name="额度测试机构",
        daily_ai_quota=daily,
        monthly_budget_cents=monthly_cents,
    )
    db.add(org)
    db.commit()
    return org


def test_sixth_anonymous_ai_call_is_blocked(db_session):
    identity = PublicIdentity.from_parts("192.0.2.1", "pytest-agent")

    for _ in range(5):
        check_public_rate(db_session, identity, "ai")
    with pytest.raises(QuotaExceeded):
        check_public_rate(db_session, identity, "ai")


def test_retrieval_minute_limit_is_enforced(db_session):
    identity = PublicIdentity.from_parts("192.0.2.2", "pytest-agent")

    for _ in range(30):
        check_public_rate(db_session, identity, "retrieval")
    with pytest.raises(QuotaExceeded):
        check_public_rate(db_session, identity, "retrieval")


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


def test_identity_is_pseudonymous_and_stable():
    assert PublicIdentity.from_parts("192.0.2.3", "pytest-agent") == PublicIdentity.from_parts(
        "192.0.2.3", "pytest-agent"
    )
    assert len(PublicIdentity.from_parts("192.0.2.3", "pytest-agent")) == 64
