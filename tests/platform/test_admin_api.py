import hashlib

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.platform.db import get_session
from app.platform.models import StaffSession
from app.platform.security import hash_password
from tests.platform.factories import seed_org_roles


@pytest.fixture
def api_client(db_session):
    def override_db():
        yield db_session

    app.dependency_overrides[get_session] = override_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def seeded_identity(db_session, slug="auth-demo"):
    return seed_org_roles(
        db_session,
        slug=slug,
        password_hash=hash_password("safe-password"),
    )


def test_login_rejects_wrong_password_and_unknown_account_identically(api_client, db_session):
    fixture = seeded_identity(db_session)

    wrong_password = api_client.post(
        "/api/staff/auth/login",
        json={"email": fixture.owner.email, "password": "wrong-password"},
    )
    unknown_account = api_client.post(
        "/api/staff/auth/login",
        json={"email": "missing@example.invalid", "password": "wrong-password"},
    )

    assert wrong_password.status_code == 401
    assert unknown_account.status_code == 401
    assert wrong_password.json()["detail"] == "邮箱或密码不正确"
    assert unknown_account.json()["detail"] == "邮箱或密码不正确"


def test_login_sets_secure_cookie_contract_and_stores_only_token_hash(
    api_client,
    db_session,
):
    fixture = seeded_identity(db_session)

    response = api_client.post(
        "/api/staff/auth/login",
        json={"email": fixture.owner.email.upper(), "password": "safe-password"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["email"] == fixture.owner.email
    assert payload["csrf_token"]
    assert payload["memberships"] == [
        {"org_slug": fixture.org.slug, "org_name": fixture.org.name, "role": "owner"}
    ]
    cookie_header = response.headers["set-cookie"]
    assert "rca_session=" in cookie_header
    assert "HttpOnly" in cookie_header
    assert "SameSite=lax" in cookie_header
    assert "Path=/" in cookie_header

    stored_sessions = db_session.query(StaffSession).all()
    assert len(stored_sessions) == 1
    raw_cookie = api_client.cookies.get("rca_session")
    assert stored_sessions[0].token_hash == hashlib.sha256(raw_cookie.encode()).hexdigest()
    assert stored_sessions[0].token_hash != raw_cookie


def test_production_login_marks_cookie_secure(api_client, db_session, monkeypatch):
    fixture = seeded_identity(db_session, slug="production")
    monkeypatch.setenv("APP_ENV", "production")

    response = api_client.post(
        "/api/staff/auth/login",
        json={"email": fixture.owner.email, "password": "safe-password"},
    )

    assert response.status_code == 200
    assert "; Secure" in response.headers["set-cookie"]


def test_inactive_staff_cannot_log_in(api_client, db_session):
    fixture = seeded_identity(db_session, slug="inactive")
    fixture.owner.active = False
    db_session.commit()

    response = api_client.post(
        "/api/staff/auth/login",
        json={"email": fixture.owner.email, "password": "safe-password"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "邮箱或密码不正确"


def test_me_and_logout_require_session_and_csrf(api_client, db_session):
    fixture = seeded_identity(db_session, slug="roundtrip")
    assert api_client.get("/api/staff/auth/me").status_code == 401

    login_response = api_client.post(
        "/api/staff/auth/login",
        json={"email": fixture.owner.email, "password": "safe-password"},
    )
    payload = login_response.json()
    me_response = api_client.get("/api/staff/auth/me")
    assert me_response.status_code == 200
    assert me_response.json()["email"] == fixture.owner.email
    assert me_response.json()["csrf_token"] == payload["csrf_token"]

    missing_csrf = api_client.post("/api/staff/auth/logout")
    assert missing_csrf.status_code == 403

    logout_response = api_client.post(
        "/api/staff/auth/logout",
        headers={"X-CSRF-Token": payload["csrf_token"]},
    )
    assert logout_response.status_code == 200
    assert api_client.get("/api/staff/auth/me").status_code == 401
    assert db_session.query(StaffSession).count() == 0

