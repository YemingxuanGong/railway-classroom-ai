from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.platform.db import get_session
from app.platform.models import Membership, MembershipRole, User
from app.platform.security import hash_password
from app.platform.task_models import TaskOpenCounter
from tests.platform.factories import seed_org_roles


def _headers(csrf: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf}


def _login(client: TestClient, email: str, password: str = "safe-password") -> str:
    response = client.post(
        "/api/staff/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def _four_mode_body() -> dict:
    return {
        mode: {
            "title": f"受电弓 {mode} 讲解",
            "body": "受电弓从接触网取得电能，供电力机车牵引使用。",
            "suggested_questions": ["受电弓有什么作用？"],
        }
        for mode in ("public", "student", "advanced", "teacher")
    }


def test_plan3_http_e2e_review_task_anonymous_stats_and_withdrawal(db_session, monkeypatch):
    monkeypatch.setenv("ANONYMOUS_IDENTITY_SECRET", "plan3-e2e-secret")
    monkeypatch.setenv("PLATFORM_MONTHLY_BUDGET_CENTS", "100000")
    password_hash = hash_password("safe-password")
    fixture = seed_org_roles(
        db_session,
        slug="plan3-e2e",
        password_hash=password_hash,
    )
    teacher = User(
        email="plan3-teacher@example.invalid",
        password_hash=password_hash,
    )
    db_session.add(teacher)
    db_session.flush()
    db_session.add(
        Membership(
            organization_id=fixture.org.id,
            user_id=teacher.id,
            role=MembershipRole.TEACHER.value,
        )
    )
    db_session.commit()

    def override_db():
        yield db_session

    app.dependency_overrides[get_session] = override_db
    editor_client = TestClient(app)
    reviewer_client = TestClient(app)
    teacher_client = TestClient(app)
    owner_client = TestClient(app)
    visitor_client = TestClient(app)
    base = f"/api/staff/orgs/{fixture.org.slug}"
    try:
        editor_csrf = _login(editor_client, fixture.editor.email)
        reviewer_csrf = _login(reviewer_client, fixture.reviewer.email)
        teacher_csrf = _login(teacher_client, teacher.email)
        owner_csrf = _login(owner_client, fixture.owner.email)

        source = reviewer_client.post(
            f"{base}/sources",
            headers=_headers(reviewer_csrf),
            json={
                "title": "受电弓公开教学资料",
                "publisher": "课程项目组",
                "url": "https://example.invalid/pantograph",
                "published_on": "2026-12-20",
                "accessed_on": "2026-12-28",
                "rights_basis": "项目自行编写，未收录第三方原文",
            },
        )
        assert source.status_code == 200, source.text
        version = editor_client.post(
            f"{base}/exhibits",
            headers=_headers(editor_csrf),
            json={
                "zone_id": fixture.zone.id,
                "slug": "plan3-pantograph",
                "title": "受电弓怎样工作",
            },
        ).json()
        updated = editor_client.put(
            f"{base}/versions/{version['id']}",
            headers=_headers(editor_csrf),
            json={
                "body_json": _four_mode_body(),
                "contains_ai_draft": False,
                "source_ids": [source.json()["id"]],
            },
        )
        assert updated.status_code == 200, updated.text
        assert editor_client.post(
            f"{base}/versions/{version['id']}/submit",
            headers=_headers(editor_csrf),
        ).status_code == 200
        approved = reviewer_client.post(
            f"{base}/versions/{version['id']}/approve",
            headers=_headers(reviewer_csrf),
            json={"comment": "来源与正文核对通过"},
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["state"] == "published"

        published_exhibits = teacher_client.get(f"{base}/published-exhibits")
        assert published_exhibits.status_code == 200
        selected = next(
            item
            for item in published_exhibits.json()
            if item["id"] == version["exhibit_id"]
        )
        created_task = teacher_client.post(
            f"{base}/task-sheets",
            headers=_headers(teacher_csrf),
            json={
                "title": "受电弓能量观察任务",
                "instructions": "阅读展项并记录能量转换过程。",
                "age_range": "初中",
                "expires_at": (
                    datetime.now(timezone.utc) + timedelta(days=7)
                ).isoformat(),
                "items": [
                    {
                        "exhibit_id": selected["id"],
                        "task_text": "记录受电弓从接触网取得的能量如何被利用。",
                        "selected_questions": selected["suggested_questions"],
                    }
                ],
            },
        )
        assert created_task.status_code == 200, created_task.text
        sheet = created_task.json()
        task_version_id = sheet["versions"][0]["id"]
        published_task = teacher_client.post(
            f"{base}/task-sheets/{sheet['id']}/publish",
            headers=_headers(teacher_csrf),
            json={"version_id": task_version_id},
        )
        assert published_task.status_code == 200, published_task.text
        assert published_task.json()["state"] == "published"

        assert visitor_client.get(f"/task/{sheet['activity_code']}").status_code == 200
        public_task = visitor_client.get(
            f"/api/public/tasks/{sheet['activity_code']}"
        )
        assert public_task.status_code == 200
        assert "不收集学生答案" in public_task.json()["notice"]
        assert db_session.query(TaskOpenCounter).one().open_count == 1

        public_exhibit = visitor_client.get(
            f"/api/public/exhibits/{fixture.org.slug}/plan3-pantograph"
        )
        assert public_exhibit.status_code == 200

        before_withdraw = owner_client.get(f"{base}/stats")
        assert before_withdraw.status_code == 200
        stats_before = before_withdraw.json()
        assert stats_before["totals"]["task_page_opens"] == 1
        assert stats_before["totals"]["exhibit_visits"] == 1
        assert stats_before["publication"]["published"] == 1

        withdrawn = reviewer_client.post(
            f"{base}/versions/{version['id']}/withdraw",
            headers=_headers(reviewer_csrf),
            json={"reason": "展项内容维护"},
        )
        assert withdrawn.status_code == 200

        assert visitor_client.get(
            f"/api/public/exhibits/{fixture.org.slug}/plan3-pantograph"
        ).status_code == 404
        assert visitor_client.post(
            "/api/public/ask",
            json={
                "org_slug": fixture.org.slug,
                "exhibit_slug": "plan3-pantograph",
                "mode": "public",
                "question": "受电弓有什么作用？",
            },
        ).status_code == 404
        assert visitor_client.get(
            f"/api/public/tasks/{sheet['activity_code']}"
        ).status_code == 404
        assert teacher_client.get(
            f"{base}/task-sheets/{sheet['id']}/qr.svg"
        ).status_code == 409
        assert db_session.query(TaskOpenCounter).one().open_count == 1

        after_withdraw = owner_client.get(f"{base}/stats")
        assert after_withdraw.status_code == 200
        stats_after = after_withdraw.json()
        assert stats_after["totals"]["task_page_opens"] == 1
        assert stats_after["publication"]["published"] == 0
        assert "student_answer" not in after_withdraw.text
        assert "completion_rate" not in after_withdraw.text

        assert owner_csrf
    finally:
        app.dependency_overrides.clear()
