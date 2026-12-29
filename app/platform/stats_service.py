"""匿名聚合统计的原子计数、日期范围校验与机构查询。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import and_, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.platform.models import ContentVersion, Exhibit, Exhibition, Organization, Zone, utcnow
from app.platform.public_models import UsageCounter
from app.platform.stats_models import ExhibitUsageCounter, FeedbackTypeDailyCounter
from app.platform.task_models import TaskOpenCounter


MODE_COLUMNS = {
    "public": "mode_public",
    "student": "mode_student",
    "advanced": "mode_advanced",
    "teacher": "mode_teacher",
}
FEEDBACK_TYPES = ("helpful", "content_error", "unresolved")
DEFAULT_RANGE_DAYS = 30
MAX_RANGE_DAYS = 366


class StatsValidationError(ValueError):
    """统计日期范围或事件类型不合法。"""


class StatsOrganizationNotFound(LookupError):
    """统计查询对应的机构不存在。"""


@dataclass(frozen=True, slots=True)
class ModeUsageSummary:
    public: int
    student: int
    advanced: int
    teacher: int


@dataclass(frozen=True, slots=True)
class FeedbackTypeSummary:
    helpful: int
    content_error: int
    unresolved: int


@dataclass(frozen=True, slots=True)
class ExhibitStatsRow:
    exhibit_id: str
    slug: str
    title: str
    exhibition_title: str
    zone_title: str
    visits: int
    modes: ModeUsageSummary


@dataclass(frozen=True, slots=True)
class OrganizationStats:
    organization_id: str
    organization_slug: str
    start_date: date
    end_date: date
    exhibit_visits: int
    ai_calls: int
    retrieval_calls: int
    no_result_count: int
    evidence_miss_count: int
    model_no_result_count: int
    feedback_count: int
    task_page_opens: int
    mode_usage: ModeUsageSummary
    feedback_types: FeedbackTypeSummary
    published_versions: int
    pending_review_versions: int
    exhibits: tuple[ExhibitStatsRow, ...]


def _as_utc(value: datetime | None) -> datetime:
    current = value or utcnow()
    if current.tzinfo is None:
        return current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc)


def usage_date_for(now: datetime | None = None) -> str:
    """返回匿名日计数使用的 UTC 日期字符串。"""

    return _as_utc(now).date().isoformat()


def _resolve_date(value: date | datetime | str | None, fallback: date) -> date:
    if value is None:
        return fallback
    if isinstance(value, datetime):
        return _as_utc(value).date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise StatsValidationError("日期必须使用 YYYY-MM-DD 格式") from exc
    raise StatsValidationError("日期格式不正确")


def resolve_date_range(
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
    *,
    now: datetime | None = None,
) -> tuple[date, date]:
    """把可选的起止日期规范为 UTC 闭区间，并限制最大查询跨度。"""

    today = _as_utc(now).date()
    end = _resolve_date(end_date, today)
    default_start = end - timedelta(days=DEFAULT_RANGE_DAYS - 1)
    start = _resolve_date(start_date, default_start)
    if start > end:
        raise StatsValidationError("开始日期不能晚于结束日期")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise StatsValidationError(f"统计日期范围不能超过 {MAX_RANGE_DAYS} 天")
    return start, end


def _upsert_increment(
    db: Session,
    model,
    values: dict,
    *,
    bump_column: str,
    conflict_columns: list[str],
) -> None:
    dialect = db.get_bind().dialect.name
    if dialect == "sqlite":
        statement = sqlite_insert(model).values(**values)
    elif dialect == "postgresql":
        statement = pg_insert(model).values(**values)
    else:
        raise RuntimeError(f"不支持的数据库方言：{dialect}")
    statement = statement.on_conflict_do_update(
        index_elements=conflict_columns,
        set_={bump_column: getattr(model, bump_column) + 1},
    )
    db.execute(statement)
    db.flush()


def _exhibit_counter_values(
    organization_id: str,
    exhibit_id: str,
    usage_date: str,
    *,
    visits: int = 0,
    mode_column: str | None = None,
) -> dict:
    values = {
        "id": str(uuid4()),
        "organization_id": organization_id,
        "exhibit_id": exhibit_id,
        "usage_date": usage_date,
        "visits": visits,
        "mode_public": 0,
        "mode_student": 0,
        "mode_advanced": 0,
        "mode_teacher": 0,
    }
    if mode_column is not None:
        values[mode_column] = 1
    return values


def increment_exhibit_visit(
    db: Session,
    organization_id: str,
    exhibit_id: str,
    *,
    now: datetime | None = None,
) -> None:
    """原子累加某机构某展项的匿名访问次数。"""

    _upsert_increment(
        db,
        ExhibitUsageCounter,
        _exhibit_counter_values(
            organization_id,
            exhibit_id,
            usage_date_for(now),
            visits=1,
        ),
        bump_column="visits",
        conflict_columns=["organization_id", "usage_date", "exhibit_id"],
    )


def increment_mode_usage(
    db: Session,
    organization_id: str,
    exhibit_id: str,
    mode: str,
    *,
    now: datetime | None = None,
) -> None:
    """原子累加某展项讲解模式的使用次数。"""

    mode_column = MODE_COLUMNS.get(mode)
    if mode_column is None:
        raise StatsValidationError("讲解模式不正确")
    _upsert_increment(
        db,
        ExhibitUsageCounter,
        _exhibit_counter_values(
            organization_id,
            exhibit_id,
            usage_date_for(now),
            mode_column=mode_column,
        ),
        bump_column=mode_column,
        conflict_columns=["organization_id", "usage_date", "exhibit_id"],
    )


def increment_feedback_type_counter(
    db: Session,
    organization_id: str,
    feedback_type: str,
    *,
    now: datetime | None = None,
) -> None:
    """原子累加某机构某类型的匿名反馈数量。"""

    if feedback_type not in FEEDBACK_TYPES:
        raise StatsValidationError("反馈类型不正确")
    _upsert_increment(
        db,
        FeedbackTypeDailyCounter,
        {
            "id": str(uuid4()),
            "organization_id": organization_id,
            "usage_date": usage_date_for(now),
            "feedback_type": feedback_type,
            "count": 1,
        },
        bump_column="count",
        conflict_columns=["organization_id", "usage_date", "feedback_type"],
    )


def _usage_totals(
    db: Session,
    organization_id: str,
    start: date,
    end: date,
) -> tuple[int, int, int, int, int, int]:
    row = (
        db.query(
            func.coalesce(func.sum(UsageCounter.ai_calls), 0),
            func.coalesce(func.sum(UsageCounter.retrieval_calls), 0),
            func.coalesce(func.sum(UsageCounter.no_result_count), 0),
            func.coalesce(func.sum(UsageCounter.evidence_miss_count), 0),
            func.coalesce(func.sum(UsageCounter.model_no_result_count), 0),
            func.coalesce(func.sum(UsageCounter.feedback_count), 0),
        )
        .filter(
            UsageCounter.organization_id == organization_id,
            UsageCounter.usage_date >= start.isoformat(),
            UsageCounter.usage_date <= end.isoformat(),
        )
        .one()
    )
    return tuple(int(value or 0) for value in row)


def _feedback_type_totals(
    db: Session,
    organization_id: str,
    start: date,
    end: date,
) -> FeedbackTypeSummary:
    rows = (
        db.query(
            FeedbackTypeDailyCounter.feedback_type,
            func.coalesce(func.sum(FeedbackTypeDailyCounter.count), 0),
        )
        .filter(
            FeedbackTypeDailyCounter.organization_id == organization_id,
            FeedbackTypeDailyCounter.usage_date >= start.isoformat(),
            FeedbackTypeDailyCounter.usage_date <= end.isoformat(),
        )
        .group_by(FeedbackTypeDailyCounter.feedback_type)
        .all()
    )
    counts = {feedback_type: 0 for feedback_type in FEEDBACK_TYPES}
    for feedback_type, count in rows:
        if feedback_type in counts:
            counts[feedback_type] = int(count or 0)
    return FeedbackTypeSummary(**counts)


def _exhibit_rows(
    db: Session,
    organization_id: str,
    start: date,
    end: date,
) -> tuple[ExhibitStatsRow, ...]:
    usage_rows = (
        db.query(
            ExhibitUsageCounter.exhibit_id,
            func.coalesce(func.sum(ExhibitUsageCounter.visits), 0),
            func.coalesce(func.sum(ExhibitUsageCounter.mode_public), 0),
            func.coalesce(func.sum(ExhibitUsageCounter.mode_student), 0),
            func.coalesce(func.sum(ExhibitUsageCounter.mode_advanced), 0),
            func.coalesce(func.sum(ExhibitUsageCounter.mode_teacher), 0),
        )
        .filter(
            ExhibitUsageCounter.organization_id == organization_id,
            ExhibitUsageCounter.usage_date >= start.isoformat(),
            ExhibitUsageCounter.usage_date <= end.isoformat(),
        )
        .group_by(ExhibitUsageCounter.exhibit_id)
        .all()
    )
    by_exhibit = {row[0]: row[1:] for row in usage_rows}
    catalog_rows = (
        db.query(Exhibit, Exhibition.title, Zone.title)
        .join(
            Zone,
            and_(
                Zone.id == Exhibit.zone_id,
                Zone.organization_id == Exhibit.organization_id,
            ),
        )
        .join(
            Exhibition,
            and_(
                Exhibition.id == Zone.exhibition_id,
                Exhibition.organization_id == Zone.organization_id,
            ),
        )
        .filter(Exhibit.organization_id == organization_id)
        .order_by(Exhibition.title, Zone.title, Exhibit.title, Exhibit.id)
        .all()
    )
    result: list[ExhibitStatsRow] = []
    for exhibit, exhibition_title, zone_title in catalog_rows:
        visits, public, student, advanced, teacher = by_exhibit.get(
            exhibit.id, (0, 0, 0, 0, 0)
        )
        result.append(
            ExhibitStatsRow(
                exhibit_id=exhibit.id,
                slug=exhibit.slug,
                title=exhibit.title,
                exhibition_title=exhibition_title,
                zone_title=zone_title,
                visits=int(visits or 0),
                modes=ModeUsageSummary(
                    public=int(public or 0),
                    student=int(student or 0),
                    advanced=int(advanced or 0),
                    teacher=int(teacher or 0),
                ),
            )
        )
    return tuple(result)


def get_organization_stats(
    db: Session,
    organization_id: str,
    *,
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
    now: datetime | None = None,
) -> OrganizationStats:
    """查询本机构的匿名聚合统计，不返回任何访客级明细。"""

    organization = db.get(Organization, organization_id)
    if organization is None:
        raise StatsOrganizationNotFound("机构不存在")
    start, end = resolve_date_range(start_date, end_date, now=now)

    (
        ai_calls,
        retrieval_calls,
        no_result_count,
        evidence_miss_count,
        model_no_result_count,
        feedback_count,
    ) = _usage_totals(db, organization_id, start, end)
    task_page_opens = int(
        db.query(
            func.coalesce(func.sum(TaskOpenCounter.open_count), 0)
        )
        .filter(
            TaskOpenCounter.organization_id == organization_id,
            TaskOpenCounter.usage_date >= start.isoformat(),
            TaskOpenCounter.usage_date <= end.isoformat(),
        )
        .scalar()
        or 0
    )
    feedback_types = _feedback_type_totals(db, organization_id, start, end)
    exhibits = _exhibit_rows(db, organization_id, start, end)
    publication_counts = dict(
        db.query(ContentVersion.state, func.count(ContentVersion.id))
        .filter(
            ContentVersion.organization_id == organization_id,
            ContentVersion.state.in_(("published", "pending_review")),
        )
        .group_by(ContentVersion.state)
        .all()
    )
    mode_usage = ModeUsageSummary(
        public=sum(item.modes.public for item in exhibits),
        student=sum(item.modes.student for item in exhibits),
        advanced=sum(item.modes.advanced for item in exhibits),
        teacher=sum(item.modes.teacher for item in exhibits),
    )
    return OrganizationStats(
        organization_id=organization.id,
        organization_slug=organization.slug,
        start_date=start,
        end_date=end,
        exhibit_visits=sum(item.visits for item in exhibits),
        ai_calls=ai_calls,
        retrieval_calls=retrieval_calls,
        no_result_count=no_result_count,
        evidence_miss_count=evidence_miss_count,
        model_no_result_count=model_no_result_count,
        feedback_count=feedback_count,
        task_page_opens=task_page_opens,
        mode_usage=mode_usage,
        feedback_types=feedback_types,
        published_versions=int(publication_counts.get("published", 0)),
        pending_review_versions=int(publication_counts.get("pending_review", 0)),
        exhibits=exhibits,
    )
