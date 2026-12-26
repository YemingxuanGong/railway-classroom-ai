import hashlib

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.platform.db import get_session
from app.platform.models import (
    AuditLog,
    LoginAttempt,
    Membership,
    MembershipRole,
    SourceRecord,
    StaffSession,
    User,
)
from app.platform.security import hash_password
from tests.platform.factories import (
    create_pending_version_with_source,
    publish_valid_version,
    seed_org_roles,
)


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


def test_login_throttles_after_repeated_failures_and_hashes_identifiers(
    api_client,
    db_session,
):
    fixture = seeded_identity(db_session, slug="throttle")

    for attempt in range(5):
        response = api_client.post(
            "/api/staff/auth/login",
            json={"email": fixture.owner.email, "password": "wrong-password"},
        )
        assert response.status_code == 401, (attempt, response.text)

    sixth_failure = api_client.post(
        "/api/staff/auth/login",
        json={"email": fixture.owner.email, "password": "wrong-password"},
    )
    assert sixth_failure.status_code == 429
    assert int(sixth_failure.headers.get("retry-after", "0")) > 0

    correct_password_after_lockout = api_client.post(
        "/api/staff/auth/login",
        json={"email": fixture.owner.email, "password": "safe-password"},
    )
    assert correct_password_after_lockout.status_code == 429

    attempts = db_session.query(LoginAttempt).all()
    failed = [row for row in attempts if not row.succeeded]
    assert len(failed) >= 5
    for row in attempts:
        assert len(row.email_hash) == 64
        assert len(row.client_hash) == 64
        assert fixture.owner.email not in row.email_hash
        assert "testclient" not in row.client_hash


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


def _login_as(api_client, email: str, password: str = "safe-password") -> str:
    response = api_client.post(
        "/api/staff/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return response.json()["csrf_token"]


def test_editor_cannot_call_approve_endpoint(api_client, db_session):
    fixture = seeded_identity(db_session)
    csrf_token = _login_as(api_client, fixture.editor.email)
    version = create_pending_version_with_source(db_session, fixture, "项目自行概括公开资料")

    response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/versions/{version.id}/approve",
        headers={"X-CSRF-Token": csrf_token},
        json={"comment": "越权通过"},
    )

    assert response.status_code == 403


def test_org_b_route_cannot_return_org_a_resource(api_client, db_session):
    password_hash = hash_password("safe-password")
    a = seed_org_roles(db_session, slug="org-a", password_hash=password_hash)
    b = seed_org_roles(db_session, slug="org-b", password_hash=password_hash)
    publish_valid_version(db_session, a)
    _login_as(api_client, b.owner.email)

    response = api_client.get(f"/api/staff/orgs/{b.org.slug}/exhibitions")

    assert response.status_code == 200
    assert a.exhibition.id not in response.text
    assert a.exhibit.id not in response.text


def test_owner_can_create_draft_and_editor_can_update(api_client, db_session):
    fixture = seeded_identity(db_session)
    owner_csrf = _login_as(api_client, fixture.owner.email)

    create_response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/exhibits",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "zone_id": fixture.zone.id,
            "slug": "new-exhibit",
            "title": "新展项",
        },
    )

    assert create_response.status_code == 200
    version_id = create_response.json()["id"]

    editor_csrf = _login_as(api_client, fixture.editor.email)
    update_response = api_client.put(
        f"/api/staff/orgs/{fixture.org.slug}/versions/{version_id}",
        headers={"X-CSRF-Token": editor_csrf},
        json={
            "body_json": {
                "public": {"title": "新展项", "body": "这是公开讲解正文", "suggested_questions": ["这是什么？"]},
                "student": {"title": "新展项", "body": "学生正文", "suggested_questions": []},
                "advanced": {"title": "新展项", "body": "深入正文", "suggested_questions": []},
                "teacher": {"title": "新展项", "body": "教师正文", "suggested_questions": []},
            }
        },
    )

    assert update_response.status_code == 200
    assert update_response.json()["body_json"]["public"]["body"] == "这是公开讲解正文"


def test_draft_edit_writes_before_after_audit_diff(api_client, db_session):
    fixture = seeded_identity(db_session)
    owner_csrf = _login_as(api_client, fixture.owner.email)

    create_response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/exhibits",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "zone_id": fixture.zone.id,
            "slug": "audit-exhibit",
            "title": "审计展项",
        },
    )
    version_id = create_response.json()["id"]

    update_response = api_client.put(
        f"/api/staff/orgs/{fixture.org.slug}/versions/{version_id}",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "body_json": {
                "public": {
                    "title": "审计展项",
                    "body": "修改后的公开正文",
                    "suggested_questions": ["修改后的问题"],
                },
                "student": {"title": "审计展项", "body": "", "suggested_questions": []},
                "advanced": {"title": "审计展项", "body": "", "suggested_questions": []},
                "teacher": {"title": "审计展项", "body": "", "suggested_questions": []},
            }
        },
    )
    assert update_response.status_code == 200

    audit = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.entity_type == "content_version",
            AuditLog.entity_id == version_id,
            AuditLog.action == "edit_draft",
        )
        .one()
    )
    metadata = audit.metadata_json
    assert metadata["body_before"]["public"]["body"] == ""
    assert metadata["body_after"]["public"]["body"] == "修改后的公开正文"
    assert metadata["changed_fields"] == ["public.body", "public.suggested_questions"]
    assert metadata["contains_ai_draft"] == {"before": False, "after": False}
    assert metadata["sources"]["before"] == []
    assert metadata["sources"]["after"] == []


def test_catalog_creation_writes_audit_records(api_client, db_session):
    fixture = seeded_identity(db_session)
    owner_csrf = _login_as(api_client, fixture.owner.email)
    base = f"/api/staff/orgs/{fixture.org.slug}"

    exhibition_response = api_client.post(
        f"{base}/exhibitions",
        headers={"X-CSRF-Token": owner_csrf},
        json={"slug": "audit-exhibition", "title": "审计展馆"},
    )
    assert exhibition_response.status_code == 200
    exhibition_id = exhibition_response.json()["id"]

    zone_response = api_client.post(
        f"{base}/exhibitions/{exhibition_id}/zones",
        headers={"X-CSRF-Token": owner_csrf},
        json={"slug": "audit-zone", "title": "审计展区"},
    )
    assert zone_response.status_code == 200
    zone_id = zone_response.json()["id"]

    exhibition_audit = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.entity_type == "exhibition",
            AuditLog.entity_id == exhibition_id,
            AuditLog.action == "create",
        )
        .one()
    )
    zone_audit = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.entity_type == "zone",
            AuditLog.entity_id == zone_id,
            AuditLog.action == "create",
        )
        .one()
    )
    assert exhibition_audit.actor_id == fixture.owner.id
    assert zone_audit.actor_id == fixture.owner.id
    assert exhibition_audit.metadata_json["slug"] == "audit-exhibition"
    assert zone_audit.metadata_json["slug"] == "audit-zone"


def test_exhibit_and_source_creation_write_audit_records(api_client, db_session):
    fixture = seeded_identity(db_session)
    owner_csrf = _login_as(api_client, fixture.owner.email)
    base = f"/api/staff/orgs/{fixture.org.slug}"

    exhibit_response = api_client.post(
        f"{base}/exhibits",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "zone_id": fixture.zone.id,
            "slug": "audited-exhibit",
            "title": "已审计展项",
        },
    )
    assert exhibit_response.status_code == 200
    exhibit_id = exhibit_response.json()["exhibit_id"]

    source_response = api_client.post(
        f"{base}/sources",
        headers={"X-CSRF-Token": owner_csrf},
        json=valid_source_payload(),
    )
    assert source_response.status_code == 200
    source_id = source_response.json()["id"]

    exhibit_audit = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.organization_id == fixture.org.id,
            AuditLog.entity_type == "exhibit",
            AuditLog.entity_id == exhibit_id,
            AuditLog.action == "create_draft",
        )
        .one()
    )
    source_audit = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.organization_id == fixture.org.id,
            AuditLog.entity_type == "source_record",
            AuditLog.entity_id == source_id,
            AuditLog.action == "create",
        )
        .one()
    )

    assert exhibit_audit.actor_id == fixture.owner.id
    assert exhibit_audit.metadata_json == {
        "slug": "audited-exhibit",
        "title": "已审计展项",
    }
    assert source_audit.actor_id == fixture.owner.id
    assert source_audit.metadata_json == {"title": valid_source_payload()["title"]}


def _valid_four_mode_body(title: str, text: str) -> dict:
    return {
        mode: {"title": title, "body": f"{text}-{mode}", "suggested_questions": ["这是什么？"]}
        for mode in ("public", "student", "advanced", "teacher")
    }


def test_empty_org_can_create_catalog_and_publish_through_admin_api(
    api_client,
    db_session,
):
    fixture = seeded_identity(db_session, slug="empty-org")
    db_session.delete(fixture.exhibit)
    db_session.flush()
    db_session.delete(fixture.zone)
    db_session.flush()
    db_session.delete(fixture.exhibition)
    db_session.commit()
    owner_csrf = _login_as(api_client, fixture.owner.email)
    base = f"/api/staff/orgs/{fixture.org.slug}"

    exhibition_response = api_client.post(
        f"{base}/exhibitions",
        headers={"X-CSRF-Token": owner_csrf},
        json={"slug": "hunan-exhibition", "title": "湖南铁路装备科普展"},
    )
    assert exhibition_response.status_code == 200
    exhibition_id = exhibition_response.json()["id"]

    zone_response = api_client.post(
        f"{base}/exhibitions/{exhibition_id}/zones",
        headers={"X-CSRF-Token": owner_csrf},
        json={"slug": "locomotive-zone", "title": "机车动力展区"},
    )
    assert zone_response.status_code == 200
    zone_id = zone_response.json()["id"]

    exhibit_response = api_client.post(
        f"{base}/exhibits",
        headers={"X-CSRF-Token": owner_csrf},
        json={"zone_id": zone_id, "slug": "steam-locomotive", "title": "蒸汽机车"},
    )
    assert exhibit_response.status_code == 200
    version_id = exhibit_response.json()["id"]
    exhibit_id = exhibit_response.json()["exhibit_id"]

    source_response = api_client.post(
        f"{base}/sources",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "title": "公开铁路科普资料",
            "publisher": "公开机构",
            "url": "https://example.invalid/railway-source",
            "published_on": "2026-01-01",
            "accessed_on": "2026-12-26",
            "rights_basis": "项目自行概括公开资料",
        },
    )
    assert source_response.status_code == 200
    source_id = source_response.json()["id"]

    update_response = api_client.put(
        f"{base}/versions/{version_id}",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "body_json": _valid_four_mode_body("蒸汽机车", "公开讲解正文"),
            "source_ids": [source_id],
        },
    )
    assert update_response.status_code == 200

    submit_response = api_client.post(
        f"{base}/versions/{version_id}/submit",
        headers={"X-CSRF-Token": owner_csrf},
    )
    assert submit_response.status_code == 200

    reviewer_csrf = _login_as(api_client, fixture.reviewer.email)
    approve_response = api_client.post(
        f"{base}/versions/{version_id}/approve",
        headers={"X-CSRF-Token": reviewer_csrf},
        json={"comment": "资料和四模式正文已审核"},
    )
    assert approve_response.status_code == 200
    assert approve_response.json()["state"] == "published"

    exhibitions = api_client.get(f"{base}/exhibitions").json()
    zones = api_client.get(f"{base}/exhibitions/{exhibition_id}/zones").json()
    exhibits = api_client.get(f"{base}/zones/{zone_id}/exhibits").json()
    versions = api_client.get(f"{base}/exhibits/{exhibit_id}/versions").json()
    detail = api_client.get(f"{base}/versions/{version_id}").json()
    assert exhibitions[0]["id"] == exhibition_id
    assert zones[0]["id"] == zone_id
    assert exhibits[0]["id"] == exhibit_id
    assert versions[0]["id"] == version_id
    assert detail["body_json"]["public"]["body"].startswith("公开讲解正文")
    assert detail["contains_ai_draft"] is False


def test_catalog_creation_is_role_protected_and_cross_org_hidden(
    api_client,
    db_session,
):
    password_hash = hash_password("safe-password")
    org_a = seed_org_roles(db_session, slug="catalog-a", password_hash=password_hash)
    org_b = seed_org_roles(db_session, slug="catalog-b", password_hash=password_hash)

    reviewer_csrf = _login_as(api_client, org_a.reviewer.email)
    denied = api_client.post(
        f"/api/staff/orgs/{org_a.org.slug}/exhibitions",
        headers={"X-CSRF-Token": reviewer_csrf},
        json={"slug": "forbidden", "title": "不允许创建"},
    )
    assert denied.status_code == 403

    teacher = User(email="teacher-catalog@example.invalid", password_hash=password_hash)
    db_session.add(teacher)
    db_session.flush()
    db_session.add(
        Membership(
            organization_id=org_a.org.id,
            user_id=teacher.id,
            role=MembershipRole.TEACHER.value,
        )
    )
    db_session.commit()
    teacher_csrf = _login_as(api_client, teacher.email)
    teacher_denied = api_client.post(
        f"/api/staff/orgs/{org_a.org.slug}/exhibitions",
        headers={"X-CSRF-Token": teacher_csrf},
        json={"slug": "teacher-forbidden", "title": "教师不能创建"},
    )
    assert teacher_denied.status_code == 403

    b_owner_csrf = _login_as(api_client, org_b.owner.email)
    hidden_zones = api_client.get(
        f"/api/staff/orgs/{org_b.org.slug}/exhibitions/{org_a.exhibition.id}/zones"
    )
    hidden_versions = api_client.get(
        f"/api/staff/orgs/{org_b.org.slug}/exhibits/{org_a.exhibit.id}/versions"
    )
    assert hidden_zones.status_code == 404
    assert hidden_versions.status_code == 404


def test_published_version_cannot_be_edited_through_api(api_client, db_session):
    fixture = seeded_identity(db_session)
    version = publish_valid_version(db_session, fixture)
    editor_csrf = _login_as(api_client, fixture.editor.email)

    response = api_client.put(
        f"/api/staff/orgs/{fixture.org.slug}/versions/{version.id}",
        headers={"X-CSRF-Token": editor_csrf},
        json={
            "body_json": {
                "public": {"title": "覆盖", "body": "不能修改已发布版本", "suggested_questions": []},
                "student": {"title": "覆盖", "body": "不能修改已发布版本", "suggested_questions": []},
                "advanced": {"title": "覆盖", "body": "不能修改已发布版本", "suggested_questions": []},
                "teacher": {"title": "覆盖", "body": "不能修改已发布版本", "suggested_questions": []},
            }
        },
    )

    assert response.status_code == 409


def test_reviewer_can_approve_withdraw_and_editor_restore(api_client, db_session):
    fixture = seeded_identity(db_session)
    version = publish_valid_version(db_session, fixture)

    reviewer_csrf = _login_as(api_client, fixture.reviewer.email)
    withdraw_response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/versions/{version.id}/withdraw",
        headers={"X-CSRF-Token": reviewer_csrf},
        json={"reason": "发现来源需要更正"},
    )
    assert withdraw_response.status_code == 200
    assert withdraw_response.json()["state"] == "withdrawn"

    editor_csrf = _login_as(api_client, fixture.editor.email)
    restore_response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/versions/{version.id}/restore",
        headers={"X-CSRF-Token": editor_csrf},
    )
    assert restore_response.status_code == 200
    assert restore_response.json()["state"] == "draft"


def test_editor_can_revise_published_version_and_published_body_is_unchanged(
    api_client,
    db_session,
):
    fixture = seeded_identity(db_session)
    version = publish_valid_version(db_session, fixture)
    published_public_body = version.body_json["public"]["body"]
    editor_csrf = _login_as(api_client, fixture.editor.email)

    response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/versions/{version.id}/revise",
        headers={"X-CSRF-Token": editor_csrf},
    )

    assert response.status_code == 200
    assert response.json()["state"] == "draft"
    assert response.json()["version_number"] == version.version_number + 1
    assert response.json()["id"] != version.id

    published = api_client.get(f"/api/staff/orgs/{fixture.org.slug}/versions/{version.id}")
    assert published.status_code == 200
    assert published.json()["body_json"]["public"]["body"] == published_public_body


def test_revise_requires_editor_role_and_rejects_non_published_state(
    api_client,
    db_session,
):
    fixture = seeded_identity(db_session)
    version = publish_valid_version(db_session, fixture)

    reviewer_csrf = _login_as(api_client, fixture.reviewer.email)
    denied = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/versions/{version.id}/revise",
        headers={"X-CSRF-Token": reviewer_csrf},
    )
    assert denied.status_code == 403

    editor_csrf = _login_as(api_client, fixture.editor.email)
    draft_response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/versions/{version.id}/revise",
        headers={"X-CSRF-Token": editor_csrf},
    )
    assert draft_response.status_code == 200
    non_published = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/versions/{draft_response.json()['id']}/revise",
        headers={"X-CSRF-Token": editor_csrf},
    )
    assert non_published.status_code == 409


def test_org_a_route_is_hidden_from_org_b_member(api_client, db_session):
    password_hash = hash_password("safe-password")
    a = seed_org_roles(db_session, slug="org-a", password_hash=password_hash)
    b = seed_org_roles(db_session, slug="org-b", password_hash=password_hash)
    _login_as(api_client, b.owner.email)

    response = api_client.get(f"/api/staff/orgs/{a.org.slug}/exhibitions")

    assert response.status_code == 404


def valid_source_payload():
    return {
        "title": "公开科普资料",
        "publisher": "公开机构",
        "url": "https://example.invalid/source",
        "published_on": "2026-01-01",
        "accessed_on": "2026-12-26",
        "rights_basis": "项目自行概括公开资料，未收录原文",
    }


def test_editor_cannot_create_source(api_client, db_session):
    fixture = seeded_identity(db_session)
    csrf_token = _login_as(api_client, fixture.editor.email)

    response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/sources",
        headers={"X-CSRF-Token": csrf_token},
        json=valid_source_payload(),
    )

    assert response.status_code == 403


def test_reviewer_can_create_and_list_org_sources(api_client, db_session):
    fixture = seeded_identity(db_session)
    csrf_token = _login_as(api_client, fixture.reviewer.email)

    create_response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/sources",
        headers={"X-CSRF-Token": csrf_token},
        json=valid_source_payload(),
    )
    assert create_response.status_code == 200
    assert create_response.json()["review_state"] == "approved"

    list_response = api_client.get(f"/api/staff/orgs/{fixture.org.slug}/sources")
    assert list_response.status_code == 200
    assert list_response.json()[0]["id"] == create_response.json()["id"]


def test_cross_org_source_is_hidden_and_cannot_be_bound(api_client, db_session):
    password_hash = hash_password("safe-password")
    a = seed_org_roles(db_session, slug="source-org-a", password_hash=password_hash)
    b = seed_org_roles(db_session, slug="source-org-b", password_hash=password_hash)

    reviewer_a = _login_as(api_client, a.reviewer.email)
    source_response = api_client.post(
        f"/api/staff/orgs/{a.org.slug}/sources",
        headers={"X-CSRF-Token": reviewer_a},
        json=valid_source_payload(),
    )
    source_id = source_response.json()["id"]

    _login_as(api_client, b.reviewer.email)
    hidden_list = api_client.get(f"/api/staff/orgs/{b.org.slug}/sources")
    assert source_id not in hidden_list.text

    b_owner_csrf = _login_as(api_client, b.owner.email)
    create_response = api_client.post(
        f"/api/staff/orgs/{b.org.slug}/exhibits",
        headers={"X-CSRF-Token": b_owner_csrf},
        json={"zone_id": b.zone.id, "slug": "cross-source", "title": "跨机构来源测试"},
    )
    version_id = create_response.json()["id"]
    bind_response = api_client.put(
        f"/api/staff/orgs/{b.org.slug}/versions/{version_id}",
        headers={"X-CSRF-Token": b_owner_csrf},
        json={
            "body_json": {
                "public": {"title": "跨机构", "body": "正文", "suggested_questions": []},
                "student": {"title": "跨机构", "body": "正文", "suggested_questions": []},
                "advanced": {"title": "跨机构", "body": "正文", "suggested_questions": []},
                "teacher": {"title": "跨机构", "body": "正文", "suggested_questions": []},
            },
            "source_ids": [source_id],
        },
    )
    assert bind_response.status_code == 404


def test_source_creation_rejects_invalid_url_and_placeholder_rights(api_client, db_session):
    fixture = seeded_identity(db_session)
    csrf_token = _login_as(api_client, fixture.reviewer.email)

    invalid_url = valid_source_payload() | {"url": "ftp://example.invalid/source"}
    url_response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/sources",
        headers={"X-CSRF-Token": csrf_token},
        json=invalid_url,
    )
    assert url_response.status_code == 400

    placeholder_rights = valid_source_payload() | {"rights_basis": "未知"}
    rights_response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/sources",
        headers={"X-CSRF-Token": csrf_token},
        json=placeholder_rights,
    )
    assert rights_response.status_code == 400


def test_full_api_publish_workflow_with_bound_sources(api_client, db_session):
    fixture = seeded_identity(db_session)
    reviewer_csrf = _login_as(api_client, fixture.reviewer.email)
    source_response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/sources",
        headers={"X-CSRF-Token": reviewer_csrf},
        json=valid_source_payload(),
    )
    source_id = source_response.json()["id"]

    editor_csrf = _login_as(api_client, fixture.editor.email)
    create_response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/exhibits",
        headers={"X-CSRF-Token": editor_csrf},
        json={"zone_id": fixture.zone.id, "slug": "publish-workflow", "title": "完整发布流程"},
    )
    version_id = create_response.json()["id"]

    update_response = api_client.put(
        f"/api/staff/orgs/{fixture.org.slug}/versions/{version_id}",
        headers={"X-CSRF-Token": editor_csrf},
        json={
            "body_json": {
                "public": {"title": "完整发布", "body": "公开正文", "suggested_questions": ["这是什么？"]},
                "student": {"title": "完整发布", "body": "学生正文", "suggested_questions": []},
                "advanced": {"title": "完整发布", "body": "深入正文", "suggested_questions": []},
                "teacher": {"title": "完整发布", "body": "教师正文", "suggested_questions": []},
            },
            "source_ids": [source_id],
        },
    )
    assert update_response.status_code == 200
    assert len(update_response.json()["body_json"]) == 4

    submit_response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/versions/{version_id}/submit",
        headers={"X-CSRF-Token": editor_csrf},
    )
    assert submit_response.status_code == 200

    reviewer_csrf = _login_as(api_client, fixture.reviewer.email)
    approve_response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/versions/{version_id}/approve",
        headers={"X-CSRF-Token": reviewer_csrf},
        json={"comment": "来源与正文核对通过"},
    )
    assert approve_response.status_code == 200, approve_response.text
    assert approve_response.json()["state"] == "published"
    assert db_session.query(SourceRecord).filter(SourceRecord.id == source_id).one().review_state == "approved"


def test_malformed_mode_body_is_rejected_without_500(api_client, db_session):
    fixture = seeded_identity(db_session)
    owner_csrf = _login_as(api_client, fixture.owner.email)
    create_response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/exhibits",
        headers={"X-CSRF-Token": owner_csrf},
        json={"zone_id": fixture.zone.id, "slug": "invalid-body", "title": "校验正文"},
    )
    version_id = create_response.json()["id"]

    non_string_body = api_client.put(
        f"/api/staff/orgs/{fixture.org.slug}/versions/{version_id}",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "body_json": {
                "public": {"title": "正文", "body": 42, "suggested_questions": []},
                "student": {"title": "正文", "body": "学生正文", "suggested_questions": []},
                "advanced": {"title": "正文", "body": "深入正文", "suggested_questions": []},
                "teacher": {"title": "正文", "body": "教师正文", "suggested_questions": []},
            }
        },
    )
    assert non_string_body.status_code == 422

    missing_mode = api_client.put(
        f"/api/staff/orgs/{fixture.org.slug}/versions/{version_id}",
        headers={"X-CSRF-Token": owner_csrf},
        json={
            "body_json": {
                "public": {"title": "正文", "body": "正文", "suggested_questions": []},
            }
        },
    )
    assert missing_mode.status_code == 422


def test_published_exhibit_qr_endpoint_returns_downloadable_svg(api_client, db_session):
    fixture = seeded_identity(db_session, slug="qr-published")
    publish_valid_version(db_session, fixture)
    _login_as(api_client, fixture.owner.email)

    response = api_client.get(
        f"/api/staff/orgs/{fixture.org.slug}/exhibits/{fixture.exhibit.id}/qr.svg"
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert response.text.startswith("<svg")
    assert "attachment;" in response.headers["content-disposition"]


def test_qr_endpoint_rejects_unpublished_and_cross_org_exhibits(api_client, db_session):
    draft_fixture = seeded_identity(db_session, slug="qr-draft")
    _login_as(api_client, draft_fixture.owner.email)
    unpublished = api_client.get(
        f"/api/staff/orgs/{draft_fixture.org.slug}/exhibits/{draft_fixture.exhibit.id}/qr.svg"
    )
    assert unpublished.status_code == 409

    other = seeded_identity(db_session, slug="qr-other")
    cross_org = api_client.get(
        f"/api/staff/orgs/{draft_fixture.org.slug}/exhibits/{other.exhibit.id}/qr.svg"
    )
    assert cross_org.status_code == 404

