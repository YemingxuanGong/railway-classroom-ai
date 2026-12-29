"""访客问答、反馈、用量与匿名频率限制的持久化模型。"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.platform.db import Base
from app.platform.models import utcnow


class AnswerRecord(Base):
    __tablename__ = "answer_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "exhibit_id"],
            ["exhibits.organization_id", "exhibits.id"],
            name="fk_answer_record_same_org_exhibit",
        ),
        ForeignKeyConstraint(
            ["organization_id", "content_version_id"],
            ["content_versions.organization_id", "content_versions.id"],
            name="fk_answer_record_same_org_version",
        ),
        ForeignKeyConstraint(
            ["organization_id", "exhibit_id", "content_version_id"],
            [
                "content_versions.organization_id",
                "content_versions.exhibit_id",
                "content_versions.id",
            ],
            name="fk_answer_record_same_exhibit_version",
        ),
        UniqueConstraint("organization_id", "id", name="uq_answer_record_org_id"),
        UniqueConstraint(
            "organization_id",
            "exhibit_id",
            "content_version_id",
            "id",
            name="uq_answer_record_full_key",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    exhibit_id: Mapped[str] = mapped_column(ForeignKey("exhibits.id"), index=True)
    content_version_id: Mapped[str] = mapped_column(ForeignKey("content_versions.id"), index=True)
    mode: Mapped[str] = mapped_column(String(20))
    retrieval_scope: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30))
    question_json: Mapped[dict] = mapped_column(JSON, default=dict)
    answer_json: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence_json: Mapped[list] = mapped_column(JSON, default=list)
    model_id: Mapped[str] = mapped_column(String(80))
    prompt_version: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "exhibit_id"],
            ["exhibits.organization_id", "exhibits.id"],
            name="fk_feedback_same_org_exhibit",
        ),
        ForeignKeyConstraint(
            ["organization_id", "content_version_id"],
            ["content_versions.organization_id", "content_versions.id"],
            name="fk_feedback_same_org_version",
        ),
        ForeignKeyConstraint(
            ["organization_id", "answer_id"],
            ["answer_records.organization_id", "answer_records.id"],
            name="fk_feedback_same_org_answer",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "exhibit_id", "content_version_id", "answer_id"],
            [
                "answer_records.organization_id",
                "answer_records.exhibit_id",
                "answer_records.content_version_id",
                "answer_records.id",
            ],
            name="fk_feedback_answer_full_key",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    answer_id: Mapped[str] = mapped_column(ForeignKey("answer_records.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    exhibit_id: Mapped[str] = mapped_column(ForeignKey("exhibits.id"), index=True)
    content_version_id: Mapped[str] = mapped_column(ForeignKey("content_versions.id"), index=True)
    mode: Mapped[str] = mapped_column(String(20), default="public")
    retrieval_scope: Mapped[str] = mapped_column(String(20), default="unavailable")
    question_json: Mapped[dict] = mapped_column(JSON, default=dict)
    answer_json: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence_json: Mapped[list] = mapped_column(JSON, default=list)
    model_id: Mapped[str] = mapped_column(String(80), default="")
    prompt_version: Mapped[str] = mapped_column(String(40), default="")
    feedback_type: Mapped[str] = mapped_column(String(30))
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    process_status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UsageCounter(Base):
    __tablename__ = "usage_counters"
    __table_args__ = (
        UniqueConstraint("organization_id", "usage_date", name="uq_usage_org_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    usage_date: Mapped[str] = mapped_column(String(10))
    ai_calls: Mapped[int] = mapped_column(Integer, default=0)
    ai_quota_used: Mapped[int] = mapped_column(Integer, default=0)
    retrieval_calls: Mapped[int] = mapped_column(Integer, default=0)
    no_result_count: Mapped[int] = mapped_column(Integer, default=0)
    evidence_miss_count: Mapped[int] = mapped_column(Integer, default=0)
    model_no_result_count: Mapped[int] = mapped_column(Integer, default=0)
    feedback_count: Mapped[int] = mapped_column(Integer, default=0)


class MonthlyUsageCounter(Base):
    __tablename__ = "monthly_usage_counters"
    __table_args__ = (
        UniqueConstraint("organization_id", "usage_month", name="uq_monthly_usage_org_month"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    usage_month: Mapped[str] = mapped_column(String(7))
    ai_calls: Mapped[int] = mapped_column(Integer, default=0)
    ai_quota_used: Mapped[int] = mapped_column(Integer, default=0)


class PlatformMonthlyUsage(Base):
    __tablename__ = "platform_monthly_usage"
    __table_args__ = (
        UniqueConstraint("usage_month", name="uq_platform_monthly_usage_month"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    usage_month: Mapped[str] = mapped_column(String(7))
    ai_calls: Mapped[int] = mapped_column(Integer, default=0)


class AnonymousThrottle(Base):
    __tablename__ = "anonymous_throttles"
    __table_args__ = (
        UniqueConstraint("key_hash", "window_start", name="uq_anonymous_throttle_key_window"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    key_hash: Mapped[str] = mapped_column(String(64), index=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    count: Mapped[int] = mapped_column(Integer, default=0)


class QuotaReservationRecord(Base):
    """额度预留的持久化账本，用于崩溃后的幂等释放和审计。"""

    __tablename__ = "quota_reservations"
    __table_args__ = (
        Index("ix_quota_reservation_status_expires", "status", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    usage_date: Mapped[str] = mapped_column(String(10))
    usage_month: Mapped[str] = mapped_column(String(7))
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
