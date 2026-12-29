from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Table, Text, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.platform.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MembershipRole(str, Enum):
    OWNER = "owner"
    EDITOR = "editor"
    REVIEWER = "reviewer"
    TEACHER = "teacher"


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    license_status: Mapped[str] = mapped_column(String(20), default="pilot")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    daily_ai_quota: Mapped[int] = mapped_column(default=500)
    monthly_budget_cents: Mapped[int] = mapped_column(default=50000)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("organization_id", "user_id", name="uq_membership_user_org"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    organization: Mapped[Organization] = relationship()
    user: Mapped[User] = relationship()


class StaffSession(Base):
    __tablename__ = "staff_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LoginAttempt(Base):
    __tablename__ = "staff_login_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    email_hash: Mapped[str] = mapped_column(String(64), index=True)
    client_hash: Mapped[str] = mapped_column(String(64), index=True)
    succeeded: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RegistrationAttempt(Base):
    __tablename__ = "staff_registration_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    email_hash: Mapped[str] = mapped_column(String(64), index=True)
    client_hash: Mapped[str] = mapped_column(String(64), index=True)
    succeeded: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


content_version_sources = Table(
    "content_version_sources",
    Base.metadata,
    Column("content_version_id", String(36), ForeignKey("content_versions.id"), primary_key=True),
    Column("source_record_id", String(36), ForeignKey("source_records.id"), primary_key=True),
)


class Exhibition(Base):
    __tablename__ = "exhibitions"
    __table_args__ = (UniqueConstraint("organization_id", "slug", name="uq_exhibition_org_slug"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    slug: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Zone(Base):
    __tablename__ = "zones"
    __table_args__ = (UniqueConstraint("organization_id", "exhibition_id", "slug", name="uq_zone_org_exhibition_slug"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    exhibition_id: Mapped[str] = mapped_column(ForeignKey("exhibitions.id"), index=True)
    slug: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Exhibit(Base):
    __tablename__ = "exhibits"
    __table_args__ = (
        UniqueConstraint("organization_id", "slug", name="uq_exhibit_org_slug"),
        UniqueConstraint("organization_id", "id", name="uq_exhibit_org_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    zone_id: Mapped[str] = mapped_column(ForeignKey("zones.id"), index=True)
    slug: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(160))
    published_version_id: Mapped[str | None] = mapped_column(String(36))
    latest_version_id: Mapped[str | None] = mapped_column(String(36))
    conflict_group_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SourceRecord(Base):
    __tablename__ = "source_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    title: Mapped[str] = mapped_column(String(240))
    publisher: Mapped[str] = mapped_column(String(160))
    url: Mapped[str] = mapped_column(Text)
    published_on: Mapped[str] = mapped_column(String(40))
    accessed_on: Mapped[str] = mapped_column(String(40))
    rights_basis: Mapped[str] = mapped_column(Text)
    review_state: Mapped[str] = mapped_column(String(20), default="approved")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ImmutableSourceError(RuntimeError):
    """已保存的来源记录不允许修改，修订内容必须创建新来源记录。"""


@event.listens_for(SourceRecord, "before_update")
def _block_source_update(mapper, connection, target):
    raise ImmutableSourceError("资料来源已保存，不能修改；请创建新的来源记录")


class ContentVersion(Base):
    __tablename__ = "content_versions"
    __table_args__ = (
        UniqueConstraint("exhibit_id", "version_number", name="uq_content_version_exhibit_number"),
        UniqueConstraint("organization_id", "id", name="uq_content_version_org_id"),
        UniqueConstraint(
            "organization_id",
            "exhibit_id",
            "id",
            name="uq_content_version_org_exhibit_id",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    exhibit_id: Mapped[str] = mapped_column(ForeignKey("exhibits.id"), index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(20))
    body_json: Mapped[dict] = mapped_column(JSON, default=dict)
    contains_ai_draft: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str] = mapped_column(String(36))
    submitted_by: Mapped[str | None] = mapped_column(String(36))
    reviewed_by: Mapped[str | None] = mapped_column(String(36))
    review_comment: Mapped[str | None] = mapped_column(Text)
    withdrawn_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sources: Mapped[list[SourceRecord]] = relationship(secondary=content_version_sources)


@event.listens_for(ContentVersion.sources, "append")
def _block_source_append_after_draft(version: ContentVersion, source: SourceRecord, initiator) -> None:
    if version.state != "draft":
        raise ImmutableSourceError("只有草稿版本可以增加资料来源")


@event.listens_for(ContentVersion.sources, "remove")
def _block_source_remove_after_draft(version: ContentVersion, source: SourceRecord, initiator) -> None:
    if version.state != "draft":
        raise ImmutableSourceError("只有草稿版本可以移除资料来源")


@event.listens_for(ContentVersion.sources, "set")
def _block_source_replace_after_draft(
    version: ContentVersion,
    new_sources,
    old_sources,
    initiator,
) -> None:
    if version.state != "draft":
        raise ImmutableSourceError("只有草稿版本可以替换资料来源")


class ReviewAction(Base):
    __tablename__ = "review_actions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("content_versions.id"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(30))
    comment: Mapped[str] = mapped_column(Text)
    diff_summary: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    @classmethod
    def from_version(cls, version: ContentVersion, actor_id: str, action: str, comment: str) -> ReviewAction:
        return cls(
            organization_id=version.organization_id,
            version_id=version.id,
            actor_id=actor_id,
            action=action,
            comment=comment,
            diff_summary=f"version={version.version_number} state={version.state}",
        )


class ConflictGroup(Base):
    __tablename__ = "conflict_groups"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    reviewer_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    scope_note: Mapped[str] = mapped_column(Text)
    source_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(40))
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
