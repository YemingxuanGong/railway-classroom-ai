from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from datetime import timezone

from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.platform.db import get_session
from app.platform.models import Membership, Organization, StaffSession, User, utcnow


@dataclass(frozen=True, slots=True)
class StaffContext:
    """已认证工作人员的会话与成员上下文。"""

    user: User
    membership: Membership
    organization: Organization
    session: StaffSession | None


def _as_aware(value):
    """SQLite 可能返回无时区时间，统一转换为 UTC 感知时间。"""

    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _membership_for_org(db: Session, user_id: str, org_slug: str) -> Membership | None:
    return (
        db.query(Membership)
        .join(Organization, Membership.organization_id == Organization.id)
        .filter(Membership.user_id == user_id, Organization.slug == org_slug)
        .one_or_none()
    )


def staff_context_for(db: Session, user_id: str, org_slug: str) -> StaffContext | None:
    """不经过 HTTP 的成员上下文查询，用于服务和单元测试。"""

    user = db.get(User, user_id)
    if user is None or not user.active:
        return None
    membership = _membership_for_org(db, user_id, org_slug)
    if membership is None:
        return None
    return StaffContext(user=user, membership=membership, organization=membership.organization, session=None)


def get_current_staff(
    request: Request,
    db: Session = Depends(get_session),
    session_token: str | None = Cookie(default=None, alias="rca_session"),
    csrf_header: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> StaffContext:
    """解析会话 Cookie、机构路径参数和 CSRF 请求头。"""

    org_slug = request.path_params.get("slug")
    if not session_token or not org_slug:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="机构或会话不存在")

    token_hash = hashlib.sha256(session_token.encode()).hexdigest()
    session = (
        db.query(StaffSession)
        .filter(StaffSession.token_hash == token_hash)
        .one_or_none()
    )
    if session is None or _as_aware(session.expires_at) <= utcnow():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="机构或会话不存在")

    user = db.get(User, session.user_id)
    if user is None or not user.active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="机构或会话不存在")

    membership = _membership_for_org(db, user.id, org_slug)
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="机构或会话不存在")

    if request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
        if not csrf_header or not hmac.compare_digest(csrf_header, session.csrf_token):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="请求校验失败")

    return StaffContext(
        user=user,
        membership=membership,
        organization=membership.organization,
        session=session,
    )


def require_roles(*roles: str):
    """生成要求当前机构成员具有指定角色的 FastAPI 依赖。"""

    allowed = set(roles)

    def require_role(context: StaffContext = Depends(get_current_staff)) -> StaffContext:
        if context.membership.role not in allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="权限不足")
        return context

    return require_role
