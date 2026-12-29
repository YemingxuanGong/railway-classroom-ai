"""匿名聚合统计管理接口的响应模型。"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class StatsTotalsOut(BaseModel):
    exhibit_visits: int
    ai_calls: int
    retrieval_calls: int
    no_result_count: int
    evidence_miss_count: int
    model_no_result_count: int
    feedback_count: int
    task_page_opens: int


class ModeUsageOut(BaseModel):
    public: int
    student: int
    advanced: int
    teacher: int


class FeedbackTypesOut(BaseModel):
    helpful: int
    content_error: int
    unresolved: int


class PublicationStatsOut(BaseModel):
    published: int
    pending_review: int


class ExhibitStatsOut(BaseModel):
    exhibit_id: str
    slug: str
    title: str
    exhibition_title: str
    zone_title: str
    visits: int
    modes: ModeUsageOut


class OrganizationStatsOut(BaseModel):
    organization_id: str
    organization_slug: str
    start_date: date
    end_date: date
    totals: StatsTotalsOut
    mode_usage: ModeUsageOut
    feedback_types: FeedbackTypesOut
    publication: PublicationStatsOut
    exhibits: list[ExhibitStatsOut]
