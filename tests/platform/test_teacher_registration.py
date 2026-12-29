from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.platform.db import get_session
from app.platform.models import AuditLog, Membership, RegistrationAttempt, User
from app.platform.security import hash_password, verify_password
from tests.platform.factories import seed_org_roles


@pytest.fixture
def api_client(db_session):
    def override_db():
        yield db_session

    app.dependency_overrides[get_session] = override_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def teacher_registration_settings(monkeypatch):
    monkeypatch.setenv("TEACHER_REGISTRATION_ENABLED", "true")
    monkeypatch.setenv("TEACHER_REGISTRATION_ORG_SLUG", "hunan-demo")
    monkeypatch.setenv("TEACHER_REGISTRATION_INVITE_CODE", "school-code-2026")


def _login(api_client, email, password="safe-password"):
    response = api_client.post(
        "/api/staff/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return response


def test_teacher_can_self_register_only_as_teacher_and_login(api_client, db_session):
    fixture = seed_org_roles(
        db_session,
        slug="hunan-demo",
        password_hash=hash_password("safe-password"),
    )

    info = api_client.get("/api/staff/auth/registration-info")
    assert info.status_code == 200
    assert info.json() == {
        "enabled": True,
        "invite_required": True,
        "org_slug": "hunan-demo",
        "org_name": fixture.org.name,
    }

    rejected_privilege = api_client.post(
        "/api/staff/auth/register",
        json={
            "email": "new-teacher@example.invalid",
            "invite_code": "school-code-2026",
            "password": "teacher-password",
            "role": "owner",
        },
    )
    assert rejected_privilege.status_code == 422

    response = api_client.post(
        "/api/staff/auth/register",
        json={
            "email": "New-Teacher@Example.Invalid",
            "invite_code": "school-code-2026",
            "password": "teacher-password",
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["role"] == "teacher"
    assert response.json()["login_url"] == "/admin"

    user = db_session.query(User).filter_by(email="new-teacher@example.invalid").one()
    membership = db_session.query(Membership).filter_by(user_id=user.id).one()
    assert user.is_platform_admin is False
    assert verify_password("teacher-password", user.password_hash)
    assert user.password_hash != "teacher-password"
    assert membership.role == "teacher"
    assert membership.organization_id == fixture.org.id
    audit = db_session.query(AuditLog).filter_by(
        entity_id=membership.id,
        action="self_register",
    ).one()
    assert audit.actor_id == user.id
    assert audit.metadata_json == {"role": "teacher"}
    attempt = db_session.query(RegistrationAttempt).one()
    assert attempt.succeeded is True
    assert len(attempt.email_hash) == 64
    assert len(attempt.client_hash) == 64
    assert "new-teacher@example.invalid" not in attempt.email_hash
    assert "school-code-2026" not in attempt.email_hash

    login = _login(api_client, "new-teacher@example.invalid", "teacher-password")
    assert login.json()["memberships"] == [
        {
            "org_slug": "hunan-demo",
            "org_name": fixture.org.name,
            "role": "teacher",
        }
    ]


def test_registration_rejects_duplicate_invalid_email_and_weak_password(
    api_client,
    db_session,
):
    seed_org_roles(db_session, slug="hunan-demo")

    invalid_email = api_client.post(
        "/api/staff/auth/register",
        json={
            "email": "not-an-email",
            "invite_code": "school-code-2026",
            "password": "teacher-password",
        },
    )
    assert invalid_email.status_code == 422

    weak_password = api_client.post(
        "/api/staff/auth/register",
        json={
            "email": "teacher@example.invalid",
            "invite_code": "school-code-2026",
            "password": "short",
        },
    )
    assert weak_password.status_code == 422

    first = api_client.post(
        "/api/staff/auth/register",
        json={
            "email": "teacher@example.invalid",
            "invite_code": "school-code-2026",
            "password": "teacher-password",
        },
    )
    duplicate = api_client.post(
        "/api/staff/auth/register",
        json={
            "email": "TEACHER@example.invalid",
            "invite_code": "school-code-2026",
            "password": "another-password",
        },
    )
    assert first.status_code == 201
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "该邮箱已注册，请直接登录或联系机构负责人"
    assert db_session.query(User).filter_by(email="teacher@example.invalid").count() == 1


def test_registration_can_be_disabled_or_reports_missing_organization(
    api_client,
    db_session,
    monkeypatch,
):
    seed_org_roles(db_session, slug="hunan-demo")
    monkeypatch.setenv("TEACHER_REGISTRATION_ENABLED", "false")

    info = api_client.get("/api/staff/auth/registration-info")
    response = api_client.post(
        "/api/staff/auth/register",
        json={
            "email": "teacher@example.invalid",
            "invite_code": "school-code-2026",
            "password": "teacher-password",
        },
    )
    assert info.json()["enabled"] is False
    assert response.status_code == 403

    monkeypatch.setenv("TEACHER_REGISTRATION_ENABLED", "true")
    monkeypatch.setenv("TEACHER_REGISTRATION_ORG_SLUG", "missing-org")
    missing = api_client.post(
        "/api/staff/auth/register",
        json={
            "email": "teacher@example.invalid",
            "invite_code": "school-code-2026",
            "password": "teacher-password",
        },
    )
    assert missing.status_code == 503


def test_registration_fails_closed_without_a_strong_invite_code(
    api_client,
    db_session,
    monkeypatch,
):
    seed_org_roles(db_session, slug="hunan-demo")
    payload = {
        "email": "teacher@example.invalid",
        "invite_code": "school-code-2026",
        "password": "teacher-password",
    }

    monkeypatch.delenv("TEACHER_REGISTRATION_INVITE_CODE", raising=False)
    assert api_client.get("/api/staff/auth/registration-info").json()["enabled"] is False
    assert api_client.post("/api/staff/auth/register", json=payload).status_code == 503

    monkeypatch.setenv("TEACHER_REGISTRATION_INVITE_CODE", "too-short")
    assert api_client.get("/api/staff/auth/registration-info").json()["enabled"] is False
    assert api_client.post("/api/staff/auth/register", json=payload).status_code == 503
    assert db_session.query(User).filter_by(email="teacher@example.invalid").count() == 0


def test_wrong_invite_code_is_rate_limited_and_never_stores_secrets(
    api_client,
    db_session,
):
    seed_org_roles(db_session, slug="hunan-demo")

    for attempt in range(5):
        response = api_client.post(
            "/api/staff/auth/register",
            json={
                "email": "teacher@example.invalid",
                "invite_code": f"wrong-code-{attempt:02d}",
                "password": "teacher-password",
            },
        )
        assert response.status_code == 403
        assert response.json()["detail"] == "邀请码不正确"

    throttled = api_client.post(
        "/api/staff/auth/register",
        json={
            "email": "teacher@example.invalid",
            "invite_code": "school-code-2026",
            "password": "teacher-password",
        },
    )
    assert throttled.status_code == 429
    assert int(throttled.headers["retry-after"]) > 0
    assert db_session.query(User).filter_by(email="teacher@example.invalid").count() == 0
    attempts = db_session.query(RegistrationAttempt).all()
    assert len(attempts) == 6
    for row in attempts:
        assert len(row.email_hash) == 64
        assert len(row.client_hash) == 64
        assert "teacher@example.invalid" not in row.email_hash
        assert "school-code-2026" not in row.client_hash


def _add_teacher(db_session, fixture, email="registered-teacher@example.invalid"):
    user = User(email=email, password_hash=hash_password("safe-password"))
    db_session.add(user)
    db_session.flush()
    membership = Membership(
        organization_id=fixture.org.id,
        user_id=user.id,
        role="teacher",
    )
    db_session.add(membership)
    db_session.commit()
    return user, membership


def test_owner_can_list_members_and_assign_limited_roles(api_client, db_session):
    fixture = seed_org_roles(
        db_session,
        slug="hunan-demo",
        password_hash=hash_password("safe-password"),
    )
    teacher, teacher_membership = _add_teacher(db_session, fixture)
    owner_login = _login(api_client, fixture.owner.email)
    owner_csrf = owner_login.json()["csrf_token"]

    members = api_client.get(f"/api/staff/orgs/{fixture.org.slug}/members")
    assert members.status_code == 200
    rows = members.json()
    assert [row["email"] for row in rows][0] == fixture.owner.email
    teacher_row = next(row for row in rows if row["email"] == teacher.email)
    assert teacher_row["role"] == "teacher"
    assert "password_hash" not in teacher_row

    owner_membership = db_session.query(Membership).filter_by(user_id=fixture.owner.id).one()
    cannot_assign_owner = api_client.patch(
        f"/api/staff/orgs/{fixture.org.slug}/members/{teacher_membership.id}",
        headers={"X-CSRF-Token": owner_csrf},
        json={"role": "owner"},
    )
    assert cannot_assign_owner.status_code == 422

    cannot_change_owner = api_client.patch(
        f"/api/staff/orgs/{fixture.org.slug}/members/{owner_membership.id}",
        headers={"X-CSRF-Token": owner_csrf},
        json={"role": "editor"},
    )
    assert cannot_change_owner.status_code == 409

    promoted = api_client.patch(
        f"/api/staff/orgs/{fixture.org.slug}/members/{teacher_membership.id}",
        headers={"X-CSRF-Token": owner_csrf},
        json={"role": "editor"},
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["role"] == "editor"
    db_session.refresh(teacher_membership)
    assert teacher_membership.role == "editor"
    audit = db_session.query(AuditLog).filter_by(
        entity_id=teacher_membership.id,
        action="assign_role",
    ).one()
    assert audit.actor_id == fixture.owner.id
    assert audit.metadata_json == {
        "before": "teacher",
        "after": "editor",
        "member_user_id": teacher.id,
    }


def test_non_owner_cannot_list_or_change_members_and_orgs_are_isolated(
    api_client,
    db_session,
):
    fixture = seed_org_roles(
        db_session,
        slug="hunan-demo",
        password_hash=hash_password("safe-password"),
    )
    other = seed_org_roles(
        db_session,
        slug="other-org",
        password_hash=hash_password("safe-password"),
    )
    _, teacher_membership = _add_teacher(db_session, fixture)

    editor_csrf = _login(api_client, fixture.editor.email).json()["csrf_token"]
    assert api_client.get(
        f"/api/staff/orgs/{fixture.org.slug}/members"
    ).status_code == 403
    assert api_client.patch(
        f"/api/staff/orgs/{fixture.org.slug}/members/{teacher_membership.id}",
        headers={"X-CSRF-Token": editor_csrf},
        json={"role": "reviewer"},
    ).status_code == 403

    owner_csrf = _login(api_client, other.owner.email).json()["csrf_token"]
    other_membership = db_session.query(Membership).filter_by(user_id=other.editor.id).one()
    cross_org = api_client.patch(
        f"/api/staff/orgs/{other.org.slug}/members/{other_membership.id}",
        headers={"X-CSRF-Token": owner_csrf},
        json={"role": "teacher"},
    )
    assert cross_org.status_code == 200
    cross_org_attempt = api_client.patch(
        f"/api/staff/orgs/{other.org.slug}/members/{teacher_membership.id}",
        headers={"X-CSRF-Token": owner_csrf},
        json={"role": "reviewer"},
    )
    assert cross_org_attempt.status_code == 404
