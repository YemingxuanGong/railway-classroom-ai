from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import pytest
from sqlalchemy.orm import sessionmaker

from app.corpus import Passage
from app.llm import ModelRequestError
from app.platform.models import Organization
from app.platform.public_models import (
    PlatformMonthlyUsage,
    QuotaReservationRecord,
    UsageCounter,
)
from app.platform.public_qa import (
    EvidencePlan,
    VisitorQuestion,
    answer_public_question,
)
from app.platform.quota import (
    increment_usage_counter,
    reconcile_stale_quota_reservations,
    reserve_ai_call,
)
from app.platform.public_router import DatabaseQuotaGate
from app.retrieval import SearchResult


def make_org(db, *, daily=5, monthly_cents=10000):
    org = Organization(
        slug="durable",
        name="持久化测试机构",
        daily_ai_quota=daily,
        monthly_budget_cents=monthly_cents,
    )
    db.add(org)
    db.commit()
    return org


def test_atomic_usage_counter_survives_first_row_concurrent_increments(db_session):
    org = make_org(db_session)
    session_factory = sessionmaker(bind=db_session.bind, expire_on_commit=False)
    barrier = Barrier(2)

    def increment():
        with session_factory() as session:
            barrier.wait(timeout=5)
            increment_usage_counter(session, org.id, retrieval_calls=1)
            session.commit()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: increment(), range(2)))

    counter = db_session.query(UsageCounter).filter_by(organization_id=org.id).one()
    assert counter.retrieval_calls == 2


def test_durable_reservation_transitions_and_stale_reconciliation(db_session, monkeypatch):
    monkeypatch.setenv("PLATFORM_MONTHLY_BUDGET_CENTS", "1000")
    org = make_org(db_session)
    start = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)

    reservation = reserve_ai_call(db_session, org.id, now=start)
    assert reservation is not None
    record = db_session.query(QuotaReservationRecord).one()
    assert record.status == "active"
    assert db_session.query(UsageCounter).one().ai_quota_used == 1

    released = reconcile_stale_quota_reservations(
        db_session, now=start + timedelta(minutes=10)
    )
    assert released == 1
    db_session.refresh(record)
    assert record.status == "released"
    assert db_session.query(UsageCounter).one().ai_quota_used == 0
    assert reconcile_stale_quota_reservations(
        db_session, now=start + timedelta(minutes=20)
    ) == 0


def test_consumed_reservation_is_not_reconciled_or_released_again(db_session, monkeypatch):
    monkeypatch.setenv("PLATFORM_MONTHLY_BUDGET_CENTS", "1000")
    org = make_org(db_session)
    start = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    reservation = reserve_ai_call(db_session, org.id, now=start)
    reservation.consume()

    assert reconcile_stale_quota_reservations(
        db_session, now=start + timedelta(hours=2)
    ) == 0
    with pytest.raises(Exception):
        reservation.release()
    assert db_session.query(PlatformMonthlyUsage).one().ai_calls == 1


class FailingUnexpectedModel:
    model = "unexpected"

    def complete(self, *, system_prompt, user_prompt):
        raise RuntimeError("unexpected provider wrapper error")


def test_unexpected_exception_after_reservation_releases_durable_allowance(
    db_session, monkeypatch
):
    monkeypatch.setenv("PLATFORM_MONTHLY_BUDGET_CENTS", "1000")
    org = make_org(db_session)
    passage = Passage(
        id="published:x:y:public",
        document_id="x",
        document_title="测试",
        title="讲解",
        category="展项讲解",
        text="受电弓从接触网取电。",
        source_ids=("source",),
    )
    monkeypatch.setattr(
        "app.platform.public_qa.plan_evidence",
        lambda _db, _question: EvidencePlan(
            scope="exhibit",
            evidence=(SearchResult(passage, 1.0, ("受电弓",)),),
            organization_id=org.id,
        ),
    )

    with pytest.raises(RuntimeError):
        answer_public_question(
            db_session,
            VisitorQuestion("durable", "x", "public", "受电弓从哪里取电？"),
            FailingUnexpectedModel(),
            DatabaseQuotaGate(),
        )

    record = db_session.query(QuotaReservationRecord).one()
    assert record.status == "released"
    assert db_session.query(UsageCounter).one().ai_quota_used == 0
