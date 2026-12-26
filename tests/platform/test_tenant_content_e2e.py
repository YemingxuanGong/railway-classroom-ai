from contextlib import contextmanager

from fastapi.testclient import TestClient

from app.main import app
from app.platform.db import get_session
from app.platform.security import hash_password
from tests.platform.factories import seed_org_roles


@contextmanager
def _client_with_db(db_session):
    def override_db():
        yield db_session

    app.dependency_overrides[get_session] = override_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_session, None)


def _login(client, email: str, password: str = "safe-password") -> str:
    response = client.post(
        "/api/staff/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return response.json()["csrf_token"]


def _four_mode_body(prefix: str) -> dict:
    return {
        mode: {
            "title": f"{prefix}-{mode}",
            "body": f"{prefix}-{mode}-正文",
            "suggested_questions": ["这是什么？"],
        }
        for mode in ("public", "student", "advanced", "teacher")
    }


def _valid_source_payload() -> dict:
    return {
        "title": "公开铁路科普资料",
        "publisher": "公开机构",
        "url": "https://example.invalid/railway-source",
        "published_on": "2026-01-01",
        "accessed_on": "2026-12-26",
        "rights_basis": "项目自行概括公开资料，未收录原文",
    }


def test_complete_content_lifecycle_is_isolated_between_two_orgs(db_session):
    password_hash = hash_password("safe-password")
    org_a = seed_org_roles(db_session, slug="e2e-a", password_hash=password_hash)
    org_b = seed_org_roles(db_session, slug="e2e-b", password_hash=password_hash)

    with _client_with_db(db_session) as client:
        base_a = f"/api/staff/orgs/{org_a.org.slug}"

        # 审核员建立来源；编辑创建草稿并绑定来源。
        reviewer_csrf = _login(client, org_a.reviewer.email)
        source_response = client.post(
            f"{base_a}/sources",
            headers={"X-CSRF-Token": reviewer_csrf},
            json=_valid_source_payload(),
        )
        assert source_response.status_code == 200
        source_id = source_response.json()["id"]

        editor_csrf = _login(client, org_a.editor.email)
        create_response = client.post(
            f"{base_a}/exhibits",
            headers={"X-CSRF-Token": editor_csrf},
            json={
                "zone_id": org_a.zone.id,
                "slug": "e2e-exhibit",
                "title": "端到端展项",
            },
        )
        assert create_response.status_code == 200
        version_id = create_response.json()["id"]
        exhibit_id = create_response.json()["exhibit_id"]

        update_response = client.put(
            f"{base_a}/versions/{version_id}",
            headers={"X-CSRF-Token": editor_csrf},
            json={
                "body_json": _four_mode_body("初版"),
                "source_ids": [source_id],
            },
        )
        assert update_response.status_code == 200
        original_public_body = update_response.json()["body_json"]["public"]["body"]

        submit_response = client.post(
            f"{base_a}/versions/{version_id}/submit",
            headers={"X-CSRF-Token": editor_csrf},
        )
        assert submit_response.status_code == 200
        assert submit_response.json()["state"] == "pending_review"

        self_approve = client.post(
            f"{base_a}/versions/{version_id}/approve",
            headers={"X-CSRF-Token": editor_csrf},
            json={"comment": "自己批准自己"},
        )
        assert self_approve.status_code == 403

        reviewer_csrf = _login(client, org_a.reviewer.email)
        approve_response = client.post(
            f"{base_a}/versions/{version_id}/approve",
            headers={"X-CSRF-Token": reviewer_csrf},
            json={"comment": "来源与正文核对通过"},
        )
        assert approve_response.status_code == 200
        assert approve_response.json()["state"] == "published"

        # 管理员通过 API 读取发布版本。
        detail = client.get(
            f"{base_a}/versions/{version_id}",
            headers={"X-CSRF-Token": reviewer_csrf},
        )
        assert detail.status_code == 200
        assert detail.json()["body_json"]["public"]["body"] == original_public_body

        # 通过管理 API 创建修订草稿；已发布正文不能因修订而改变。
        editor_csrf = _login(client, org_a.editor.email)
        revise_response = client.post(
            f"{base_a}/versions/{version_id}/revise",
            headers={"X-CSRF-Token": editor_csrf},
        )
        assert revise_response.status_code == 200
        draft = revise_response.json()
        assert draft["version_number"] == 2
        assert draft["state"] == "draft"

        published_after_revise = client.get(f"{base_a}/versions/{version_id}")
        assert published_after_revise.status_code == 200
        assert (
            published_after_revise.json()["body_json"]["public"]["body"]
            == original_public_body
        )

        # 当前发布版本可以撤回，历史记录仍存在。
        reviewer_csrf = _login(client, org_a.reviewer.email)
        withdraw_response = client.post(
            f"{base_a}/versions/{version_id}/withdraw",
            headers={"X-CSRF-Token": reviewer_csrf},
            json={"reason": "来源需要更正"},
        )
        assert withdraw_response.status_code == 200
        assert withdraw_response.json()["state"] == "withdrawn"

        # 已撤回版本可以恢复为新草稿，原版本不被直接改回发布。
        editor_csrf = _login(client, org_a.editor.email)
        restored = client.post(
            f"{base_a}/versions/{version_id}/restore",
            headers={"X-CSRF-Token": editor_csrf},
        )
        assert restored.status_code == 200
        assert restored.json()["state"] == "draft"
        assert restored.json()["id"] != version_id

        # 机构 B 不能读取、修改或绑定机构 A 的任何内容。
        b_owner_csrf = _login(client, org_b.owner.email)
        cross_org_org = client.get(
            f"/api/staff/orgs/{org_a.org.slug}/exhibitions",
            headers={"X-CSRF-Token": b_owner_csrf},
        )
        assert cross_org_org.status_code == 404

        cross_org_version = client.get(
            f"/api/staff/orgs/{org_b.org.slug}/versions/{version_id}",
            headers={"X-CSRF-Token": b_owner_csrf},
        )
        assert cross_org_version.status_code == 404

        cross_org_bind = client.put(
            f"/api/staff/orgs/{org_b.org.slug}/versions/{draft['id']}",
            headers={"X-CSRF-Token": b_owner_csrf},
            json={"body_json": _four_mode_body("越权"), "source_ids": [source_id]},
        )
        assert cross_org_bind.status_code == 404

        cross_org_exhibits = client.get(
            f"/api/staff/orgs/{org_b.org.slug}/exhibits/{exhibit_id}/versions",
            headers={"X-CSRF-Token": b_owner_csrf},
        )
        assert cross_org_exhibits.status_code == 404
