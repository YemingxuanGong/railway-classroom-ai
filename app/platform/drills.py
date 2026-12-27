"""不连接生产数据库和模型 API 的预算熔断演练。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from unittest.mock import patch

from app.platform import models as _models  # noqa: F401
from app.platform import public_models as _public_models  # noqa: F401
from app.platform import stats_models as _stats_models  # noqa: F401
from app.platform import task_models as _task_models  # noqa: F401
from app.platform.db import Base, create_database_engine, create_session_factory
from app.platform.models import Organization
from app.platform.quota import AI_CALL_BUDGET_CENTS, reserve_ai_call


@dataclass(frozen=True, slots=True)
class BudgetDrillResult:
    organization_cap_blocked: bool
    platform_cap_blocked: bool
    first_reservation_succeeded: bool


def _new_session():
    engine = create_database_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return engine, create_session_factory(engine)()


def run_budget_drill(now: datetime | None = None) -> BudgetDrillResult:
    """在内存 SQLite 中验证机构月预算和平台月度硬上限均只调用一次。"""

    current = now or datetime.now(timezone.utc)

    engine, organization_session = _new_session()
    try:
        organization = Organization(
            slug="drill-org-cap",
            name="机构额度演练",
            license_status="active",
            daily_ai_quota=10,
            monthly_budget_cents=AI_CALL_BUDGET_CENTS,
        )
        organization_session.add(organization)
        organization_session.commit()
        high_platform_budget = str(AI_CALL_BUDGET_CENTS * 100)
        with patch.dict(os.environ, {"PLATFORM_MONTHLY_BUDGET_CENTS": high_platform_budget}):
            first = reserve_ai_call(organization_session, organization.id, now=current)
            first_succeeded = first is not None
            if first is not None:
                first.consume()
            organization_blocked = (
                reserve_ai_call(organization_session, organization.id, now=current) is None
            )
    finally:
        organization_session.close()
        engine.dispose()

    engine, platform_session = _new_session()
    try:
        first_org = Organization(
            slug="drill-platform-a",
            name="平台额度演练甲",
            license_status="active",
            daily_ai_quota=10,
            monthly_budget_cents=AI_CALL_BUDGET_CENTS * 100,
        )
        second_org = Organization(
            slug="drill-platform-b",
            name="平台额度演练乙",
            license_status="active",
            daily_ai_quota=10,
            monthly_budget_cents=AI_CALL_BUDGET_CENTS * 100,
        )
        platform_session.add_all([first_org, second_org])
        platform_session.commit()
        platform_cap = str(AI_CALL_BUDGET_CENTS)
        with patch.dict(os.environ, {"PLATFORM_MONTHLY_BUDGET_CENTS": platform_cap}):
            first = reserve_ai_call(platform_session, first_org.id, now=current)
            if first is not None:
                first.consume()
            platform_blocked = reserve_ai_call(platform_session, second_org.id, now=current) is None
    finally:
        platform_session.close()
        engine.dispose()

    return BudgetDrillResult(
        organization_cap_blocked=organization_blocked,
        platform_cap_blocked=platform_blocked,
        first_reservation_succeeded=first_succeeded,
    )
