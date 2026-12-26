from datetime import timedelta

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.platform.db import get_session
from app.platform.dependencies import StaffContext, get_current_staff, require_roles
from app.platform.models import Membership, MembershipRole, Organization, User, utcnow
from app.platform.security import create_staff_session, hash_password


def _seed_session(db, *, role="editor", active=True, expire_delta=None):
    organization = Organization(slug="demo", name="虚拟展馆")
    user = User(
        email=f"{role}-{hash(organization.slug)}@example.invalid",
        password_hash=hash_password("safe-password"),
        active=active,
    )
    db.add_all([organization, user])
    db.flush()
    db.add(
        Membership(
            organization_id=organization.id,
            user_id=user.id,
            role=MembershipRole(role).value,
        )
    )
    raw_token, session = create_staff_session(db, user.id)
    if expire_delta is not None:
        session.expires_at = utcnow() + expire_delta
    db.commit()
    return organization, user, raw_token, session


def _build_client(db_session):
    app = FastAPI()

    @app.get("/api/staff/orgs/{slug}/profile")
    def profile(context: StaffContext = Depends(get_current_staff)):
        return {"user": context.user.email, "role": context.membership.role}

    @app.post("/api/staff/orgs/{slug}/profile")
    def profile_write(context: StaffContext = Depends(get_current_staff)):
        return {"user": context.user.email}

    @app.get("/api/staff/orgs/{slug}/editor-only")
    def editor_only(context: StaffContext = Depends(require_roles("editor", "owner"))):
        return {"user": context.user.email}

    def override_db():
        yield db_session

    app.dependency_overrides[get_session] = override_db
    return TestClient(app)


def _headers_for(session, csrf=None):
    headers = {}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return headers


def _client_with_cookie(db_session, raw_token):
    client = _build_client(db_session)
    client.cookies.set("rca_session", raw_token)
    return client


def test_mutating_request_without_csrf_returns_403(db_session):
    client = _build_client(db_session)
    _, _, raw_token, session = _seed_session(db_session)
    client.cookies.set("rca_session", raw_token)

    response = client.post("/api/staff/orgs/demo/profile")

    assert response.status_code == 403


def test_mutating_request_with_wrong_csrf_returns_403(db_session):
    _, _, raw_token, session = _seed_session(db_session)
    client = _client_with_cookie(db_session, raw_token)

    response = client.post(
        "/api/staff/orgs/demo/profile",
        headers=_headers_for(session, "not-the-real-token"),
    )

    assert response.status_code == 403


def test_expired_session_returns_404(db_session):
    _, _, raw_token, session = _seed_session(db_session, expire_delta=-timedelta(minutes=1))
    client = _client_with_cookie(db_session, raw_token)

    response = client.get(
        "/api/staff/orgs/demo/profile",
        headers=_headers_for(session, session.csrf_token),
    )

    assert response.status_code == 404


def test_inactive_user_returns_404(db_session):
    _, _, raw_token, session = _seed_session(db_session, active=False)
    client = _client_with_cookie(db_session, raw_token)

    response = client.get(
        "/api/staff/orgs/demo/profile",
        headers=_headers_for(session, session.csrf_token),
    )

    assert response.status_code == 404


def test_role_mismatch_returns_403(db_session):
    _, _, raw_token, session = _seed_session(db_session, role="teacher")
    client = _client_with_cookie(db_session, raw_token)

    response = client.get(
        "/api/staff/orgs/demo/editor-only",
        headers=_headers_for(session, session.csrf_token),
    )

    assert response.status_code == 403


def test_valid_session_and_csrf_allows_mutating_request(db_session):
    _, user, raw_token, session = _seed_session(db_session)
    client = _client_with_cookie(db_session, raw_token)

    response = client.post(
        "/api/staff/orgs/demo/profile",
        headers=_headers_for(session, session.csrf_token),
    )

    assert response.status_code == 200
    assert response.json()["user"] == user.email
