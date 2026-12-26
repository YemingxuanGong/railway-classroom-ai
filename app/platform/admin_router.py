"""工作人员身份认证路由。"""

from __future__ import annotations

import copy
import hashlib
import hmac
import os
from dataclasses import dataclass
from datetime import timedelta, timezone

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.platform.db import get_session
from app.platform.models import (
    AuditLog,
    ContentVersion,
    Exhibit,
    Exhibition,
    LoginAttempt,
    Membership,
    Organization,
    SourceRecord,
    StaffSession,
    User,
    utcnow,
)
from app.platform.schemas import (
    ApproveVersionRequest,
    ContentVersionOut,
    CreateExhibitRequest,
    ExhibitionOut,
    StaffAuthResponse,
    StaffLoginRequest,
    StaffLogoutResponse,
    StaffMembershipSummary,
    SourceCreateRequest,
    SourceOut,
    UpdateVersionRequest,
    WithdrawVersionRequest,
)
from app.platform.security import create_staff_session, hash_password, verify_password
from app.platform.content_service import (
    InvalidTransition,
    PermissionDenied,
    ResourceNotFound,
    ReviewSeparationError,
    SourceReadinessError,
    attach_approved_sources,
    approve_and_publish,
    create_exhibit_draft,
    create_revision_from_published,
    create_reviewed_source,
    get_version_for_org,
    restore_version_as_draft,
    submit_for_review,
    withdraw_version,
)
from app.platform.dependencies import get_current_staff, require_roles


SESSION_COOKIE_NAME = "rca_session"
SESSION_MAX_AGE_SECONDS = 8 * 60 * 60
LOGIN_FAILURE_LIMIT = 5
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_RETRY_AFTER_SECONDS = 15 * 60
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


def _identity_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _client_identity(request: Request) -> str:
    client_host = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent", "")
    return _identity_hash(f"{client_host}|{user_agent}")


def _login_is_throttled(db: Session, email_hash: str, client_hash: str) -> bool:
    cutoff = utcnow() - timedelta(seconds=LOGIN_WINDOW_SECONDS)
    failures = (
        db.query(LoginAttempt)
        .filter(
            or_(
                LoginAttempt.email_hash == email_hash,
                LoginAttempt.client_hash == client_hash,
            ),
            LoginAttempt.succeeded.is_(False),
            LoginAttempt.created_at >= cutoff,
        )
        .count()
    )
    return failures >= LOGIN_FAILURE_LIMIT


def _record_login_attempt(db: Session, email_hash: str, client_hash: str, succeeded: bool) -> None:
    db.add(
        LoginAttempt(
            email_hash=email_hash,
            client_hash=client_hash,
            succeeded=succeeded,
        )
    )
    db.flush()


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
    request: Request,
    response: Response,
    db: Session = Depends(get_session),
) -> StaffAuthResponse:
    """校验邮箱密码并设置工作人员会话 Cookie。"""

    normalized_email = payload.email.lower()
    email_hash = _identity_hash(normalized_email)
    client_hash = _client_identity(request)
    if _login_is_throttled(db, email_hash, client_hash):
        _record_login_attempt(db, email_hash, client_hash, succeeded=False)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="尝试次数过多，请稍后再试",
            headers={"Retry-After": str(LOGIN_RETRY_AFTER_SECONDS)},
        )

    user = (
        db.query(User)
        .filter(func.lower(User.email) == normalized_email)
        .one_or_none()
    )
    encoded = user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
    valid_password = verify_password(payload.password, encoded)
    if user is None or not user.active or not valid_password:
        _record_login_attempt(db, email_hash, client_hash, succeeded=False)
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="邮箱或密码不正确")

    _record_login_attempt(db, email_hash, client_hash, succeeded=True)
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


def _service_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ResourceNotFound):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, (PermissionDenied, ReviewSeparationError)):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, InvalidTransition):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, SourceReadinessError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="服务器内部错误")


def _version_out(version: ContentVersion) -> ContentVersionOut:
    return ContentVersionOut(
        id=version.id,
        exhibit_id=version.exhibit_id,
        version_number=version.version_number,
        state=version.state,
        body_json=version.body_json or {},
        contains_ai_draft=version.contains_ai_draft,
        created_by=version.created_by,
        submitted_by=version.submitted_by,
        reviewed_by=version.reviewed_by,
        review_comment=version.review_comment,
        withdrawn_reason=version.withdrawn_reason,
        created_at=version.created_at.isoformat(),
        submitted_at=version.submitted_at.isoformat() if version.submitted_at else None,
        reviewed_at=version.reviewed_at.isoformat() if version.reviewed_at else None,
        published_at=version.published_at.isoformat() if version.published_at else None,
        withdrawn_at=version.withdrawn_at.isoformat() if version.withdrawn_at else None,
    )


def _source_out(source: SourceRecord) -> SourceOut:
    return SourceOut(
        id=source.id,
        title=source.title,
        publisher=source.publisher,
        url=source.url,
        published_on=source.published_on,
        accessed_on=source.accessed_on,
        rights_basis=source.rights_basis,
        review_state=source.review_state,
        created_at=source.created_at.isoformat(),
    )


def _version_edit_metadata(
    version: ContentVersion,
    payload: UpdateVersionRequest,
    previous_body: dict,
    previous_sources: list[str],
    previous_contains_ai: bool,
) -> dict:
    after_body = payload.body_json.model_dump()
    source_ids = payload.source_ids
    after_sources = previous_sources if source_ids is None else sorted(set(source_ids))
    changed_fields: list[str] = []
    for mode in ("public", "student", "advanced", "teacher"):
        before_mode = previous_body.get(mode) or {}
        after_mode = after_body.get(mode) or {}
        for field in ("title", "body"):
            if before_mode.get(field, "") != after_mode.get(field, ""):
                changed_fields.append(f"{mode}.{field}")
        if before_mode.get("suggested_questions", []) != after_mode.get("suggested_questions", []):
            changed_fields.append(f"{mode}.suggested_questions")

    return {
        "body_before": previous_body,
        "body_after": after_body,
        "changed_fields": changed_fields,
        "contains_ai_draft": {"before": previous_contains_ai, "after": payload.contains_ai_draft},
        "sources": {"before": previous_sources, "after": after_sources},
    }


@router.get("/orgs/{slug}/exhibitions", response_model=list[ExhibitionOut])
def list_exhibitions(
    context=Depends(get_current_staff),
    db: Session = Depends(get_session),
):
    rows = (
        db.query(Exhibition)
        .filter(Exhibition.organization_id == context.organization.id)
        .order_by(Exhibition.created_at.asc())
        .all()
    )
    return [
        ExhibitionOut(
            id=row.id,
            slug=row.slug,
            title=row.title,
            status=row.status,
            created_at=row.created_at.isoformat(),
        )
        for row in rows
    ]


@router.post("/orgs/{slug}/exhibits", response_model=ContentVersionOut)
def create_exhibit(
    payload: CreateExhibitRequest,
    context=Depends(require_roles("owner", "editor")),
    db: Session = Depends(get_session),
):
    try:
        version = create_exhibit_draft(
            db,
            context.organization.id,
            payload.zone_id,
            payload.slug,
            payload.title,
            context.user.id,
        )
        return _version_out(version)
    except Exception as exc:
        raise _service_error(exc) from exc


@router.get("/orgs/{slug}/sources", response_model=list[SourceOut])
def list_sources(
    context=Depends(require_roles("owner", "editor", "reviewer")),
    db: Session = Depends(get_session),
):
    rows = (
        db.query(SourceRecord)
        .filter(SourceRecord.organization_id == context.organization.id)
        .order_by(SourceRecord.created_at.asc())
        .all()
    )
    return [_source_out(row) for row in rows]


@router.post("/orgs/{slug}/sources", response_model=SourceOut)
def create_source(
    payload: SourceCreateRequest,
    context=Depends(require_roles("owner", "reviewer")),
    db: Session = Depends(get_session),
):
    try:
        source = create_reviewed_source(
            db,
            context.organization.id,
            context.user.id,
            payload.title,
            payload.publisher,
            payload.url,
            payload.published_on,
            payload.accessed_on,
            payload.rights_basis,
        )
        return _source_out(source)
    except Exception as exc:
        raise _service_error(exc) from exc


@router.put("/orgs/{slug}/versions/{version_id}", response_model=ContentVersionOut)
def update_version(
    version_id: str,
    payload: UpdateVersionRequest,
    context=Depends(require_roles("owner", "editor")),
    db: Session = Depends(get_session),
):
    try:
        version = get_version_for_org(db, context.organization.id, version_id)
        if version.state != "draft":
            raise InvalidTransition("只有草稿状态可以编辑")
        previous_body = copy.deepcopy(version.body_json or {})
        previous_sources = sorted(source.id for source in version.sources)
        previous_contains_ai = version.contains_ai_draft
        version.body_json = payload.body_json.model_dump()
        version.contains_ai_draft = payload.contains_ai_draft
        if payload.source_ids is not None:
            attach_approved_sources(
                db,
                version,
                context.organization.id,
                payload.source_ids,
            )
        db.add(
            AuditLog(
                organization_id=context.organization.id,
                actor_id=context.user.id,
                entity_type="content_version",
                entity_id=version.id,
                action="edit_draft",
                metadata_json=_version_edit_metadata(
                    version,
                    payload,
                    previous_body,
                    previous_sources,
                    previous_contains_ai,
                ),
            )
        )
        db.commit()
        db.refresh(version)
        return _version_out(version)
    except Exception as exc:
        raise _service_error(exc) from exc


@router.post("/orgs/{slug}/versions/{version_id}/submit", response_model=ContentVersionOut)
def submit_version(
    version_id: str,
    context=Depends(require_roles("owner", "editor")),
    db: Session = Depends(get_session),
):
    try:
        version = submit_for_review(db, context.organization.id, version_id, context.user.id)
        return _version_out(version)
    except Exception as exc:
        raise _service_error(exc) from exc


@router.post("/orgs/{slug}/versions/{version_id}/approve", response_model=ContentVersionOut)
def approve_version(
    version_id: str,
    payload: ApproveVersionRequest,
    context=Depends(require_roles("owner", "reviewer")),
    db: Session = Depends(get_session),
):
    try:
        version = approve_and_publish(
            db,
            context.organization.id,
            version_id,
            context.user.id,
            payload.comment,
        )
        return _version_out(version)
    except Exception as exc:
        raise _service_error(exc) from exc


@router.post("/orgs/{slug}/versions/{version_id}/withdraw", response_model=ContentVersionOut)
def withdraw_publication(
    version_id: str,
    payload: WithdrawVersionRequest,
    context=Depends(require_roles("owner", "reviewer")),
    db: Session = Depends(get_session),
):
    try:
        version = withdraw_version(
            db,
            context.organization.id,
            version_id,
            context.user.id,
            payload.reason,
        )
        return _version_out(version)
    except Exception as exc:
        raise _service_error(exc) from exc


@router.post("/orgs/{slug}/versions/{version_id}/restore", response_model=ContentVersionOut)
def restore_version(
    version_id: str,
    context=Depends(require_roles("owner", "editor")),
    db: Session = Depends(get_session),
):
    try:
        version = restore_version_as_draft(
            db,
            context.organization.id,
            version_id,
            context.user.id,
        )
        return _version_out(version)
    except Exception as exc:
        raise _service_error(exc) from exc


@router.post("/orgs/{slug}/versions/{version_id}/revise", response_model=ContentVersionOut)
def revise_published_version(
    version_id: str,
    context=Depends(require_roles("owner", "editor")),
    db: Session = Depends(get_session),
):
    """从已发布版本创建新的修订草稿，已发布版本保持不可修改。"""

    try:
        version = create_revision_from_published(
            db,
            context.organization.id,
            version_id,
            context.user.id,
        )
        return _version_out(version)
    except Exception as exc:
        raise _service_error(exc) from exc
