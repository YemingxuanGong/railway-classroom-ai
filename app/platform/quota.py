"""公开问答的匿名频率、机构日额度和平台月度预算控制。"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import Request
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.platform.models import Organization
from app.platform.public_models import (
    AnonymousThrottle,
    MonthlyUsageCounter,
    PlatformMonthlyUsage,
    QuotaReservationRecord,
    UsageCounter,
)


AI_CALL_BUDGET_CENTS = 10
MAX_AI_PER_DAY = 5
MAX_AI_PER_MINUTE = 5
MAX_RETRIEVAL_PER_MINUTE = 30
MAX_TASK_READ_PER_MINUTE = 30
MAX_FEEDBACK_PER_MINUTE = 10
ALLOWED_LICENSE_STATUSES = frozenset({"active", "pilot"})
RESERVATION_TTL_SECONDS = 120


class QuotaExceeded(Exception):
    pass


class IdentitySecretMissing(RuntimeError):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _identity_secret() -> bytes:
    secret = os.getenv("ANONYMOUS_IDENTITY_SECRET", "").strip()
    if not secret:
        raise IdentitySecretMissing(
            "公开限流需要设置 ANONYMOUS_IDENTITY_SECRET 环境变量"
        )
    return secret.encode("utf-8")


def _identity_bucket(now: datetime) -> str:
    """按 UTC 日轮换，使同一访客一天内可计数，又不可离线逆推原文。"""

    return now.date().isoformat()


class PublicIdentity:
    @staticmethod
    def from_parts(
        client_host: str,
        user_agent: str,
        *,
        now: datetime | None = None,
        secret: str | None = None,
    ) -> str:
        bucket = _identity_bucket(now or _utcnow())
        key = secret.encode("utf-8") if secret else _identity_secret()
        material = f"{bucket}|{client_host}|{user_agent}".encode("utf-8")
        return hmac.new(key, material, hashlib.sha256).hexdigest()

    @staticmethod
    def from_request(request: Request) -> str:
        client_host = request.client.host if request.client else "unknown"
        trust_proxy = os.getenv("TRUST_PROXY_HEADERS", "").strip().lower() in {
            "1",
            "true",
            "yes",
        }
        if trust_proxy:
            raw_hops = os.getenv("TRUST_PROXY_HOPS", "1").strip()
            try:
                trusted_hops = int(raw_hops)
                if trusted_hops < 1 or trusted_hops > 10:
                    raise ValueError
            except ValueError:
                trusted_hops = 1
            forwarded_chain = [
                value.strip()
                for value in request.headers.get("x-forwarded-for", "").split(",")
                if value.strip()
            ]
            forwarded = (
                forwarded_chain[-trusted_hops]
                if len(forwarded_chain) >= trusted_hops
                else ""
            )
            try:
                client_host = str(ipaddress.ip_address(forwarded))
            except ValueError:
                pass
        user_agent = request.headers.get("user-agent", "")
        return PublicIdentity.from_parts(client_host, user_agent)


def _supported_dialect(db: Session) -> str:
    dialect = db.bind.dialect.name
    if dialect not in {"sqlite", "postgresql"}:
        raise RuntimeError(f"不支持的数据库方言：{dialect}")
    return dialect


def _build_upsert_statement(
    dialect: str,
    table,
    values: dict,
    bump_column: str,
    conflict_columns: list[str],
):
    values = {**values, bump_column: 1}
    if dialect == "sqlite":
        statement = sqlite_insert(table).values(**values)
    elif dialect == "postgresql":
        statement = pg_insert(table).values(**values)
    else:
        raise RuntimeError(f"不支持的数据库方言：{dialect}")
    return statement.on_conflict_do_update(
        index_elements=conflict_columns,
        set_={bump_column: getattr(table, bump_column) + 1},
    )


def _insert_or_bump(db: Session, table, values: dict, bump_column: str, conflict_columns: list[str]):
    dialect = _supported_dialect(db)
    statement = _build_upsert_statement(
        dialect, table, values, bump_column, conflict_columns
    )
    db.execute(statement)


def increment_usage_counter(
    db: Session,
    organization_id: str,
    *,
    ai_calls: int = 0,
    retrieval_calls: int = 0,
    no_result_count: int = 0,
    evidence_miss_count: int = 0,
    model_no_result_count: int = 0,
    feedback_count: int = 0,
    now: datetime | None = None,
) -> None:
    """以数据库原子 upsert 累加某机构当日统计量。"""

    current = now or _utcnow()
    usage_date = current.date().isoformat()
    amounts = {
        "ai_calls": ai_calls,
        "retrieval_calls": retrieval_calls,
        "no_result_count": no_result_count,
        "evidence_miss_count": evidence_miss_count,
        "model_no_result_count": model_no_result_count,
        "feedback_count": feedback_count,
    }
    if not any(amounts.values()):
        return
    values = {
        "id": str(uuid4()),
        "organization_id": organization_id,
        "usage_date": usage_date,
        "ai_calls": ai_calls,
        "ai_quota_used": 0,
        "retrieval_calls": retrieval_calls,
        "no_result_count": no_result_count,
        "evidence_miss_count": evidence_miss_count,
        "model_no_result_count": model_no_result_count,
        "feedback_count": feedback_count,
    }
    dialect = _supported_dialect(db)
    if dialect == "sqlite":
        statement = sqlite_insert(UsageCounter).values(**values)
    else:
        statement = pg_insert(UsageCounter).values(**values)
    statement = statement.on_conflict_do_update(
        index_elements=[UsageCounter.organization_id, UsageCounter.usage_date],
        set_={
            name: getattr(UsageCounter, name) + amount
            for name, amount in amounts.items()
            if amount
        },
    )
    db.execute(statement)
    db.flush()


def _throttle_key(
    identity: str,
    action: str,
    window_kind: str,
    window_start: datetime,
) -> str:
    material = f"{identity}|{action}|{window_kind}|{window_start.isoformat()}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _increment_anonymous(db: Session, identity: str, window_start: datetime) -> int:
    _insert_or_bump(
        db,
        AnonymousThrottle,
        {"key_hash": identity, "window_start": window_start},
        "count",
        ["key_hash", "window_start"],
    )
    db.flush()
    row = db.query(AnonymousThrottle).filter_by(
        key_hash=identity, window_start=window_start
    ).one()
    return row.count


def check_public_rate(
    db: Session,
    identity: str,
    action: str,
    *,
    now: datetime | None = None,
) -> None:
    current = now or _utcnow()
    try:
        if action == "ai":
            minute_start = current.replace(second=0, microsecond=0)
            if _increment_anonymous(
                db, _throttle_key(identity, action, "minute", minute_start), minute_start
            ) > MAX_AI_PER_MINUTE:
                raise QuotaExceeded
            day_start = current.replace(hour=0, minute=0, second=0, microsecond=0)
            if _increment_anonymous(
                db, _throttle_key(identity, action, "day", day_start), day_start
            ) > MAX_AI_PER_DAY:
                raise QuotaExceeded
        elif action == "retrieval":
            minute_start = current.replace(second=0, microsecond=0)
            if _increment_anonymous(
                db, _throttle_key(identity, action, "minute", minute_start), minute_start
            ) > MAX_RETRIEVAL_PER_MINUTE:
                raise QuotaExceeded
        elif action == "feedback":
            minute_start = current.replace(second=0, microsecond=0)
            if _increment_anonymous(
                db, _throttle_key(identity, action, "minute", minute_start), minute_start
            ) > MAX_FEEDBACK_PER_MINUTE:
                raise QuotaExceeded
        elif action == "task_read":
            minute_start = current.replace(second=0, microsecond=0)
            if _increment_anonymous(
                db, _throttle_key(identity, action, "minute", minute_start), minute_start
            ) > MAX_TASK_READ_PER_MINUTE:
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
        "ai_quota_used",
        ["organization_id", "usage_date"],
    )
    db.flush()
    row = db.query(UsageCounter).filter_by(
        organization_id=organization_id, usage_date=usage_date
    ).one()
    return row.ai_quota_used


def _increment_monthly(db: Session, organization_id: str, now: datetime) -> int:
    usage_month = now.strftime("%Y-%m")
    _insert_or_bump(
        db,
        MonthlyUsageCounter,
        {"organization_id": organization_id, "usage_month": usage_month},
        "ai_quota_used",
        ["organization_id", "usage_month"],
    )
    db.flush()
    row = db.query(MonthlyUsageCounter).filter_by(
        organization_id=organization_id, usage_month=usage_month
    ).one()
    return row.ai_quota_used


def _increment_platform_monthly(db: Session, now: datetime) -> int:
    usage_month = now.strftime("%Y-%m")
    _insert_or_bump(
        db,
        PlatformMonthlyUsage,
        {"usage_month": usage_month},
        "ai_calls",
        ["usage_month"],
    )
    db.flush()
    row = db.query(PlatformMonthlyUsage).filter_by(usage_month=usage_month).one()
    return row.ai_calls


def _decrement_daily(db: Session, organization_id: str, usage_date: str) -> None:
    db.execute(
        update(UsageCounter)
        .where(
            UsageCounter.organization_id == organization_id,
            UsageCounter.usage_date == usage_date,
            UsageCounter.ai_quota_used > 0,
        )
        .values(ai_quota_used=UsageCounter.ai_quota_used - 1)
    )


def _decrement_monthly(db: Session, organization_id: str, usage_month: str) -> None:
    db.execute(
        update(MonthlyUsageCounter)
        .where(
            MonthlyUsageCounter.organization_id == organization_id,
            MonthlyUsageCounter.usage_month == usage_month,
            MonthlyUsageCounter.ai_quota_used > 0,
        )
        .values(ai_quota_used=MonthlyUsageCounter.ai_quota_used - 1)
    )


def _decrement_platform_monthly(db: Session, usage_month: str) -> None:
    db.execute(
        update(PlatformMonthlyUsage)
        .where(
            PlatformMonthlyUsage.usage_month == usage_month,
            PlatformMonthlyUsage.ai_calls > 0,
        )
        .values(ai_calls=PlatformMonthlyUsage.ai_calls - 1)
    )


def _platform_budget_cents() -> int:
    raw = os.getenv("PLATFORM_MONTHLY_BUDGET_CENTS", "250000").strip()
    value = int(raw)
    if value < 0:
        raise RuntimeError("PLATFORM_MONTHLY_BUDGET_CENTS 不能为负数")
    return value


class InvalidQuotaReservationTransition(RuntimeError):
    pass


@dataclass(slots=True)
class QuotaReservation:
    db: Session
    organization_id: str
    usage_date: str
    usage_month: str
    record_id: str
    state: str = field(default="active", init=False, repr=False)

    def consume(self) -> None:
        """把预留标记为已消费；重复调用幂等，释放后不可再消费。"""

        if self.state == "consumed":
            return
        if self.state == "released":
            raise InvalidQuotaReservationTransition("已释放的额度不能再次消费")
        result = self.db.execute(
            update(QuotaReservationRecord)
            .where(
                QuotaReservationRecord.id == self.record_id,
                QuotaReservationRecord.status == "active",
            )
            .values(status="consumed", consumed_at=_utcnow())
        )
        self.db.commit()
        if result.rowcount == 1:
            self.state = "consumed"
            return
        current = self.db.get(QuotaReservationRecord, self.record_id)
        if current is not None and current.status == "consumed":
            self.state = "consumed"
            return
        raise InvalidQuotaReservationTransition("额度预留状态不允许消费")

    def release(self) -> None:
        """把预留返还一次；重复释放幂等，消费后不可再释放。"""

        if self.state == "released":
            return
        if self.state == "consumed":
            raise InvalidQuotaReservationTransition("已消费的额度不能再次释放")
        result = self.db.execute(
            update(QuotaReservationRecord)
            .where(
                QuotaReservationRecord.id == self.record_id,
                QuotaReservationRecord.status == "active",
            )
            .values(status="released", released_at=_utcnow())
        )
        if result.rowcount != 1:
            self.db.rollback()
            current = self.db.get(QuotaReservationRecord, self.record_id)
            if current is not None and current.status == "released":
                self.state = "released"
                return
            raise InvalidQuotaReservationTransition("额度预留状态不允许释放")
        _decrement_daily(self.db, self.organization_id, self.usage_date)
        _decrement_monthly(self.db, self.organization_id, self.usage_month)
        _decrement_platform_monthly(self.db, self.usage_month)
        self.db.commit()
        self.state = "released"


def _as_aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def reconcile_stale_quota_reservations(
    db: Session,
    *,
    now: datetime | None = None,
) -> int:
    """释放进程崩溃或异常中断后遗留的过期 active 预留。"""

    current = now or _utcnow()
    active_records = (
        db.query(QuotaReservationRecord)
        .filter(QuotaReservationRecord.status == "active")
        .all()
    )
    released = 0
    for record in active_records:
        if _as_aware(record.expires_at) > current:
            continue
        result = db.execute(
            update(QuotaReservationRecord)
            .where(
                QuotaReservationRecord.id == record.id,
                QuotaReservationRecord.status == "active",
            )
            .values(status="released", released_at=current)
        )
        if result.rowcount != 1:
            continue
        _decrement_daily(db, record.organization_id, record.usage_date)
        _decrement_monthly(db, record.organization_id, record.usage_month)
        _decrement_platform_monthly(db, record.usage_month)
        released += 1
    db.commit()
    return released


def reserve_ai_call(
    db: Session,
    organization_id: str,
    *,
    now: datetime | None = None,
) -> QuotaReservation | None:
    current = now or _utcnow()
    try:
        organization = (
            db.query(Organization)
            .filter(Organization.id == organization_id)
            .one_or_none()
        )
        if organization is None:
            return None
        if organization.license_status not in ALLOWED_LICENSE_STATUSES:
            return None
        if organization.expires_at and organization.expires_at <= current:
            return None

        allowed_monthly = max(
            0, organization.monthly_budget_cents // AI_CALL_BUDGET_CENTS
        )
        allowed_platform = _platform_budget_cents() // AI_CALL_BUDGET_CENTS

        platform_count = _increment_platform_monthly(db, current)
        if platform_count > allowed_platform:
            db.rollback()
            return None
        monthly_count = _increment_monthly(db, organization_id, current)
        if monthly_count > allowed_monthly:
            db.rollback()
            return None
        daily_count = _increment_daily(db, organization_id, current)
        if daily_count > organization.daily_ai_quota:
            db.rollback()
            return None

        reservation = QuotaReservation(
            db=db,
            organization_id=organization_id,
            usage_date=current.date().isoformat(),
            usage_month=current.strftime("%Y-%m"),
            record_id=str(uuid4()),
        )
        db.add(
            QuotaReservationRecord(
                id=reservation.record_id,
                organization_id=organization_id,
                usage_date=reservation.usage_date,
                usage_month=reservation.usage_month,
                status="active",
                created_at=current,
                expires_at=current + timedelta(seconds=RESERVATION_TTL_SECONDS),
            )
        )
        # 在模型调用前提交，避免把外部 30 秒请求留在事务中。
        db.commit()
        return reservation
    except Exception:
        db.rollback()
        return None
