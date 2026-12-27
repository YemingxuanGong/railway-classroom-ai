from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.platform.db import get_session
from app.platform.security import hash_password
from app.platform.task_models import TaskOpenCounter
from tests.platform.factories import publish_valid_version, seed_org_roles


@pytest.fixture
def api_client(db_session):
    def override_db():
        yield db_session

    app.dependency_overrides[get_session] = override_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def login(client, email, password="safe-password"):
    response = client.post("/api/staff/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return response.json()["csrf_token"]


def task_body(fixture):
    return {
        "title": "电力机车观察任务",
        "instructions": "观察页面并记录能量转换过程。",
        "age_range": "初中",
        "expires_at": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
        "items": [
            {
                "exhibit_id": fixture.exhibit.id,
                "task_text": "电力机车通过什么装置引入电能？",
                "selected_questions": ["电力机车的受电弓有什么作用？"],
            }
        ],
    }


def test_teacher_api_publish_and_anonymous_public_read(api_client, db_session):
    fixture = seed_org_roles(db_session, slug="task-api", password_hash=hash_password("safe-password"))
    publish_valid_version(db_session, fixture)
    csrf = login(api_client, fixture.owner.email)

    created = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets",
        headers={"X-CSRF-Token": csrf},
        json=task_body(fixture),
    )
    assert created.status_code == 200
    sheet = created.json()
    version_id = sheet["versions"][0]["id"]
    assert api_client.get(f"/api/public/tasks/{sheet['activity_code']}").status_code == 404
    unpublished_qr = api_client.get(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets/{sheet['id']}/qr.svg"
    )
    assert unpublished_qr.status_code == 409

    published = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets/{sheet['id']}/publish",
        headers={"X-CSRF-Token": csrf},
        json={"version_id": version_id},
    )
    assert published.status_code == 200
    qr = api_client.get(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets/{sheet['id']}/qr.svg"
    )
    assert qr.status_code == 200
    assert qr.headers["content-type"].startswith("image/svg+xml")
    assert qr.text.startswith("<svg")
    public = api_client.get(f"/api/public/tasks/{sheet['activity_code']}")
    assert public.status_code == 200
    payload = public.json()
    assert payload["title"] == "电力机车观察任务"
    assert "不收集学生答案" in payload["notice"]
    assert "student_name" not in public.text
    assert db_session.query(TaskOpenCounter).one().open_count == 1

    withdrawn = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets/{sheet['id']}/withdraw",
        headers={"X-CSRF-Token": csrf},
        json={},
    )
    assert withdrawn.status_code == 200
    assert api_client.get(f"/api/public/tasks/{sheet['activity_code']}").status_code == 404
    withdrawn_qr = api_client.get(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets/{sheet['id']}/qr.svg"
    )
    assert withdrawn_qr.status_code == 409


def test_editor_cannot_create_task_sheet(api_client, db_session):
    fixture = seed_org_roles(db_session, slug="task-api-editor", password_hash=hash_password("safe-password"))
    publish_valid_version(db_session, fixture)
    csrf = login(api_client, fixture.editor.email)
    response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets",
        headers={"X-CSRF-Token": csrf},
        json=task_body(fixture),
    )
    assert response.status_code == 403


def test_task_workspace_lists_only_published_exhibits_with_questions(api_client, db_session):
    fixture = seed_org_roles(
        db_session,
        slug="task-published-options",
        password_hash=hash_password("safe-password"),
    )
    publish_valid_version(db_session, fixture)
    draft = seed_org_roles(
        db_session,
        slug="task-draft-options",
        password_hash=hash_password("safe-password"),
    )
    login(api_client, fixture.owner.email)

    response = api_client.get(
        f"/api/staff/orgs/{fixture.org.slug}/published-exhibits"
    )

    assert response.status_code == 200
    payload = response.json()
    assert [item["id"] for item in payload] == [fixture.exhibit.id]
    assert payload[0]["content_version_id"] == fixture.exhibit.published_version_id
    assert payload[0]["suggested_questions"]
    assert draft.exhibit.id not in response.text


def test_editor_cannot_read_task_published_exhibit_options(api_client, db_session):
    fixture = seed_org_roles(
        db_session,
        slug="task-options-role",
        password_hash=hash_password("safe-password"),
    )
    publish_valid_version(db_session, fixture)
    login(api_client, fixture.editor.email)

    response = api_client.get(
        f"/api/staff/orgs/{fixture.org.slug}/published-exhibits"
    )

    assert response.status_code == 403
