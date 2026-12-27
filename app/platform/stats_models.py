"""匿名聚合统计模型：只保存机构、UTC 日期与计数。"""

from __future__ import annotations

from uuid import uuid4

from sqlalchemy import ForeignKey, ForeignKeyConstraint, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.platform.db import Base


class ExhibitUsageCounter(Base):
    """按机构和 UTC 日期汇总单个展项的访问量与四种模式使用量。"""

    __tablename__ = "exhibit_usage_counters"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "usage_date",
            "exhibit_id",
            name="uq_exhibit_usage_org_date_exhibit",
        ),
        ForeignKeyConstraint(
            ["organization_id", "exhibit_id"],
            ["exhibits.organization_id", "exhibits.id"],
            name="fk_exhibit_usage_same_org_exhibit",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    exhibit_id: Mapped[str] = mapped_column(ForeignKey("exhibits.id"), index=True)
    usage_date: Mapped[str] = mapped_column(String(10))
    visits: Mapped[int] = mapped_column(Integer, default=0)
    mode_public: Mapped[int] = mapped_column(Integer, default=0)
    mode_student: Mapped[int] = mapped_column(Integer, default=0)
    mode_advanced: Mapped[int] = mapped_column(Integer, default=0)
    mode_teacher: Mapped[int] = mapped_column(Integer, default=0)


class FeedbackTypeDailyCounter(Base):
    """按机构、UTC 日期和反馈类型汇总匿名反馈数量。"""

    __tablename__ = "feedback_type_daily_counters"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "usage_date",
            "feedback_type",
            name="uq_feedback_type_daily_org_date_type",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    usage_date: Mapped[str] = mapped_column(String(10))
    feedback_type: Mapped[str] = mapped_column(String(30))
    count: Mapped[int] = mapped_column(Integer, default=0)
