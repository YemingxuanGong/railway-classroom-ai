"""公开问答的匿名频率、机构日额度和平台月度预算控制。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Request
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.platform.models import Organization
from app.platform.public_models import (
    AnonymousThrottle,
    MonthlyUsageCounter,
    UsageCounter,
)


AI_CALL_BUDGET_CENTS = 10
MAX_AI_PER_DAY = 5
MAX_AI_PER_MINUTE = 5
MAX_RETRIEVAL_PER_MINUTE = 30


class QuotaExceeded(Exception):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PublicIdentity:
    @staticmethod
    def from_parts(client_host: str, user_agent: str) -> str:
        material = f"{client_host}|{user_agent}".encode("utf-8")
        return hashlib.sha256(material).hexdigest()

    @staticmethod
    def from_request(request: Request) -> str:
        client_host = request.client.host if request.client else "unknown"
        user_agent = request.headers.get("user-agent", "")
        return PublicIdentity.from_parts(client_host, user_agent)


def _insert_or_bump(db: Session, table, values: dict, bump_column: str, conflict_columns: list[str]):
    dialect = db.bind.dialect.name
    values = {**values, bump_column: 1}
    if dialect == "sqlite":
        statement = sqlite_insert(table).values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=conflict_columns,
            set_={bump_column: getattr(table, bump_column) + 1},
        )
    else:
        statement = pg_insert(table).values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=conflict_columns,
            set_={bump_column: getattr(table, bump_column) + 1},
        )
    db.execute(statement)


def _increment_anonymous(db: Session, identity: str, window_start: datetime) -> int:
    key_hash = hashlib.sha256(identity.encode()).hexdigest()
    _insert_or_bump(
        db,
        AnonymousThrottle,
        {"key_hash": key_hash, "window_start": window_start},
        "count",
        ["key_hash", "window_start"],
    )
    db.flush()
    row = db.query(AnonymousThrottle).filter_by(
        key_hash=key_hash, window_start=window_start
    ).one()
    return row.count


def check_public_rate(db: Session, identity: str, action: str) -> None:
    now = _utcnow()
    try:
        if action == "ai":
            minute_start = now.replace(second=0, microsecond=0)
            if _increment_anonymous(db, identity, minute_start) > MAX_AI_PER_MINUTE:
                raise QuotaExceeded
            day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            if _increment_anonymous(db, identity, day_start) > MAX_AI_PER_DAY:
                raise QuotaExceeded
        elif action == "retrieval":
            minute_start = now.replace(second=0, microsecond=0)
            if _increment_anonymous(db, identity, minute_start) > MAX_RETRIEVAL_PER_MINUTE:
                raise QuotaExceeded
        else:
            raise ValueError(f"未知公开操作类型：{action}")
        db.commit()
    except Exception:
        db.rollback()
        raise


def _increment_daily(db: Session, organization_id: str, now: datetime) -> int:
    usage_date = now.date().isoformat()
    _insert_or_bump(
        db,
        UsageCounter,
        {"organization_id": organization_id, "usage_date": usage_date},
        "ai_calls",
        ["organization_id", "usage_date"],
    )
    db.flush()
    row = db.query(UsageCounter).filter_by(
        organization_id=organization_id, usage_date=usage_date
    ).one()
    return row.ai_calls


def _increment_monthly(db: Session, organization_id: str, now: datetime) -> int:
    usage_month = now.strftime("%Y-%m")
    _insert_or_bump(
        db,
        MonthlyUsageCounter,
        {"organization_id": organization_id, "usage_month": usage_month},
        "ai_calls",
        ["organization_id", "usage_month"],
    )
    db.flush()
    row = db.query(MonthlyUsageCounter).filter_by(
        organization_id=organization_id, usage_month=usage_month
    ).one()
    return row.ai_calls


def _decrement_daily(db: Session, organization_id: str, usage_date: str) -> None:
    db.execute(
        update(UsageCounter)
        .where(
            UsageCounter.organization_id == organization_id,
            UsageCounter.usage_date == usage_date,
            UsageCounter.ai_calls > 0,
        )
        .values(ai_calls=UsageCounter.ai_calls - 1)
    )


def _decrement_monthly(db: Session, organization_id: str, usage_month: str) -> None:
    db.execute(
        update(MonthlyUsageCounter)
        .where(
            MonthlyUsageCounter.organization_id == organization_id,
            MonthlyUsageCounter.usage_month == usage_month,
            MonthlyUsageCounter.ai_calls > 0,
        )
        .values(ai_calls=MonthlyUsageCounter.ai_calls - 1)
    )


@dataclass
class _QuotaReservation:
    db: Session
    organization_id: str
    usage_date: str
    usage_month: str

    def consume(self) -> None:
        self.db.commit()

    def release(self) -> None:
        _decrement_daily(self.db, self.organization_id, self.usage_date)
        _decrement_monthly(self.db, self.organization_id, self.usage_month)
        self.db.commit()


def reserve_ai_call(db: Session, organization_id: str) -> _QuotaReservation | None:
    now = _utcnow()
    try:
        organization = (
            db.query(Organization)
            .filter(Organization.id == organization_id)
            .with_for_update()
            .one_or_none()
        )
        if organization is None:
            return None
        if organization.expires_at and organization.expires_at <= now:
            return None

        allowed_monthly = max(
            0, organization.monthly_budget_cents // AI_CALL_BUDGET_CENTS
        )
        monthly_count = _increment_monthly(db, organization_id, now)
        if monthly_count > allowed_monthly:
            db.rollback()
            return None
        daily_count = _increment_daily(db, organization_id, now)
        if daily_count > organization.daily_ai_quota:
            db.rollback()
            return None
        return _QuotaReservation(
            db=db,
            organization_id=organization_id,
            usage_date=now.date().isoformat(),
            usage_month=now.strftime("%Y-%m"),
        )
    except Exception:
        db.rollback()
        return None
