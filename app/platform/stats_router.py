"""本机构匿名聚合统计管理接口。"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.platform.db import get_session
from app.platform.dependencies import require_roles
from app.platform.stats_schemas import (
    ExhibitStatsOut,
    FeedbackTypesOut,
    ModeUsageOut,
    OrganizationStatsOut,
    PublicationStatsOut,
    StatsTotalsOut,
)
from app.platform.stats_service import (
    StatsOrganizationNotFound,
    StatsValidationError,
    get_organization_stats,
)


router = APIRouter(prefix="/api/staff/orgs/{slug}", tags=["staff-stats"])


@router.get("/stats", response_model=OrganizationStatsOut, summary="查看本机构匿名聚合统计")
def organization_stats(
    start_date: date | None = Query(default=None, description="UTC 开始日期，默认最近 30 天"),
    end_date: date | None = Query(default=None, description="UTC 结束日期"),
    context=Depends(require_roles("owner", "teacher", "reviewer")),
    db: Session = Depends(get_session),
) -> OrganizationStatsOut:
    try:
        stats = get_organization_stats(
            db,
            context.organization.id,
            start_date=start_date,
            end_date=end_date,
        )
    except StatsValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except StatsOrganizationNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return OrganizationStatsOut(
        organization_id=stats.organization_id,
        organization_slug=stats.organization_slug,
        start_date=stats.start_date,
        end_date=stats.end_date,
        totals=StatsTotalsOut(
            exhibit_visits=stats.exhibit_visits,
            ai_calls=stats.ai_calls,
            retrieval_calls=stats.retrieval_calls,
            no_result_count=stats.no_result_count,
            evidence_miss_count=stats.evidence_miss_count,
            model_no_result_count=stats.model_no_result_count,
            feedback_count=stats.feedback_count,
            task_page_opens=stats.task_page_opens,
        ),
        mode_usage=ModeUsageOut(
            public=stats.mode_usage.public,
            student=stats.mode_usage.student,
            advanced=stats.mode_usage.advanced,
            teacher=stats.mode_usage.teacher,
        ),
        feedback_types=FeedbackTypesOut(
            helpful=stats.feedback_types.helpful,
            content_error=stats.feedback_types.content_error,
            unresolved=stats.feedback_types.unresolved,
        ),
        publication=PublicationStatsOut(
            published=stats.published_versions,
            pending_review=stats.pending_review_versions,
        ),
        exhibits=[
            ExhibitStatsOut(
                exhibit_id=item.exhibit_id,
                slug=item.slug,
                title=item.title,
                exhibition_title=item.exhibition_title,
                zone_title=item.zone_title,
                visits=item.visits,
                modes=ModeUsageOut(
                    public=item.modes.public,
                    student=item.modes.student,
                    advanced=item.modes.advanced,
                    teacher=item.modes.teacher,
                ),
            )
            for item in stats.exhibits
        ],
    )
