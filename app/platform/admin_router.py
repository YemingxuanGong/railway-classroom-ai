"""工作人员身份认证路由。"""

from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass
from datetime import timezone

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.platform.db import get_session
from app.platform.models import Membership, Organization, StaffSession, User, utcnow
from app.platform.schemas import (
    StaffAuthResponse,
    StaffLoginRequest,
    StaffLogoutResponse,
    StaffMembershipSummary,
)
from app.platform.security import create_staff_session, hash_password, verify_password


SESSION_COOKIE_NAME = "rca_session"
SESSION_MAX_AGE_SECONDS = 8 * 60 * 60
_DUMMY_PASSWORD_HASH = hash_password("railway-classroom-invalid-password")

router = APIRouter(prefix="/api/staff", tags=["工作人员认证"])


@dataclass(frozen=True, slots=True)
class AuthenticatedStaffSession:
    """无机构路径依赖的当前工作人员会话。"""

    user: User
    session: StaffSession


def _aware_utc(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _is_production() -> bool:
    return os.getenv("APP_ENV", "").strip().lower() == "production"


def _membership_summaries(db: Session, user_id: str) -> list[StaffMembershipSummary]:
    rows = (
        db.query(Membership, Organization)
        .join(Organization, Membership.organization_id == Organization.id)
        .filter(Membership.user_id == user_id)
        .order_by(Organization.slug.asc())
        .all()
    )
    return [
        StaffMembershipSummary(
            org_slug=organization.slug,
            org_name=organization.name,
            role=membership.role,
        )
        for membership, organization in rows
    ]


def get_authenticated_staff_session(
    request: Request,
    db: Session = Depends(get_session),
    session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    csrf_header: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> AuthenticatedStaffSession:
    """解析当前工作人员会话，并对写请求执行 CSRF 校验。"""

    if not session_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="尚未登录")
    token_hash = hashlib.sha256(session_token.encode()).hexdigest()
    staff_session = (
        db.query(StaffSession)
        .filter(StaffSession.token_hash == token_hash)
        .one_or_none()
    )
    if staff_session is None or _aware_utc(staff_session.expires_at) <= utcnow():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="会话已失效")

    user = db.get(User, staff_session.user_id)
    if user is None or not user.active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="会话已失效")

    if request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
        if not csrf_header or not hmac.compare_digest(csrf_header, staff_session.csrf_token):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="请求校验失败")

    return AuthenticatedStaffSession(user=user, session=staff_session)


def _auth_response(db: Session, user: User, csrf_token: str) -> StaffAuthResponse:
    return StaffAuthResponse(
        id=user.id,
        email=user.email,
        csrf_token=csrf_token,
        is_platform_admin=user.is_platform_admin,
        memberships=_membership_summaries(db, user.id),
    )


@router.post("/auth/login", response_model=StaffAuthResponse)
def login(
    payload: StaffLoginRequest,
    response: Response,
    db: Session = Depends(get_session),
) -> StaffAuthResponse:
    """校验邮箱密码并设置工作人员会话 Cookie。"""

    normalized_email = payload.email.lower()
    user = (
        db.query(User)
        .filter(func.lower(User.email) == normalized_email)
        .one_or_none()
    )
    encoded = user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
    valid_password = verify_password(payload.password, encoded)
    if user is None or not user.active or not valid_password:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="邮箱或密码不正确")

    raw_token, staff_session = create_staff_session(db, user.id)
    db.commit()
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=_is_production(),
        samesite="lax",
        path="/",
    )
    return _auth_response(db, user, staff_session.csrf_token)


@router.get("/auth/me", response_model=StaffAuthResponse)
def current_staff_identity(
    auth: AuthenticatedStaffSession = Depends(get_authenticated_staff_session),
    db: Session = Depends(get_session),
) -> StaffAuthResponse:
    """返回当前工作人员和会话 CSRF 令牌。"""

    return _auth_response(db, auth.user, auth.session.csrf_token)


@router.post("/auth/logout", response_model=StaffLogoutResponse)
def logout(
    response: Response,
    auth: AuthenticatedStaffSession = Depends(get_authenticated_staff_session),
    db: Session = Depends(get_session),
) -> StaffLogoutResponse:
    """删除当前数据库会话并清除 Cookie。"""

    db.delete(auth.session)
    db.commit()
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=_is_production(),
        samesite="lax",
    )
    return StaffLogoutResponse(status="ok")
