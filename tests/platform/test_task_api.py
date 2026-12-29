import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.platform.db import get_session
from app.platform.security import hash_password
from app.platform.task_models import TaskOpenCounter, TaskSheetVersion
from tests.platform.factories import publish_valid_version, seed_org_roles


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def api_client(db_session, monkeypatch):
    monkeypatch.setenv("ANONYMOUS_IDENTITY_SECRET", "task-api-test-secret")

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
                "selected_questions": ["讲解正文是什么？"],
            }
        ],
    }


def create_published_task(api_client, db_session, slug):
    fixture = seed_org_roles(
        db_session, slug=slug, password_hash=hash_password("safe-password")
    )
    publish_valid_version(db_session, fixture)
    csrf = login(api_client, fixture.owner.email)
    created = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets",
        headers={"X-CSRF-Token": csrf},
        json=task_body(fixture),
    )
    assert created.status_code == 200
    sheet = created.json()
    published = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets/{sheet['id']}/publish",
        headers={"X-CSRF-Token": csrf},
        json={"version_id": sheet["versions"][0]["id"]},
    )
    assert published.status_code == 200
    return fixture, sheet, csrf


def is_explicit_utc(value):
    return value.endswith("Z") or value.endswith("+00:00")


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


def test_public_task_requires_anonymous_secret_and_does_not_count_rejected_reads(
    api_client, db_session, monkeypatch
):
    _fixture, sheet, _csrf = create_published_task(api_client, db_session, "task-secret")
    monkeypatch.delenv("ANONYMOUS_IDENTITY_SECRET", raising=False)

    response = api_client.get(f"/api/public/tasks/{sheet['activity_code']}")

    assert response.status_code == 503
    assert db_session.query(TaskOpenCounter).count() == 0


def test_public_task_is_rate_limited_and_rejected_reads_do_not_increment_counter(
    api_client, db_session, monkeypatch
):
    import app.platform.quota as quota_module

    _fixture, sheet, _csrf = create_published_task(api_client, db_session, "task-rate")
    monkeypatch.setattr(quota_module, "MAX_TASK_READ_PER_MINUTE", 1)

    first = api_client.get(f"/api/public/tasks/{sheet['activity_code']}")
    second = api_client.get(f"/api/public/tasks/{sheet['activity_code']}")

    assert first.status_code == 200
    assert second.status_code == 429
    assert db_session.query(TaskOpenCounter).one().open_count == 1


def test_task_open_counter_failure_is_best_effort(api_client, db_session, monkeypatch):
    import app.platform.task_router as task_router

    _fixture, sheet, _csrf = create_published_task(
        api_client, db_session, "task-counter-failure"
    )
    captured = {}
    original_increment = task_router.increment_task_open

    def broken_increment(db, view):
        db.add(
            TaskOpenCounter(
                organization_id=view.organization.id,
                usage_date="2099-01-01",
                task_sheet_id=view.sheet.id,
                task_version_id=view.version.id,
                open_count=1,
            )
        )
        db.flush()
        raise RuntimeError("counter unavailable")

    def spy_increment(db, view):
        captured["view"] = view
        return original_increment(db, view)

    monkeypatch.setattr(task_router, "increment_task_open", spy_increment)
    baseline = api_client.get(f"/api/public/tasks/{sheet['activity_code']}")
    assert baseline.status_code == 200
    assert db_session.query(TaskOpenCounter).one().open_count == 1

    monkeypatch.setattr(task_router, "increment_task_open", broken_increment)
    response = api_client.get(f"/api/public/tasks/{sheet['activity_code']}")

    assert response.status_code == 200
    assert response.json()["title"] == "电力机车观察任务"
    db_session.expire_all()
    assert db_session.query(TaskOpenCounter).one().open_count == 1
    assert captured["view"].sheet.activity_code == sheet["activity_code"]


def test_task_api_outputs_explicit_utc_and_browser_keeps_correct_expiry(
    api_client, db_session
):
    fixture = seed_org_roles(
        db_session,
        slug="task-utc",
        password_hash=hash_password("safe-password"),
    )
    publish_valid_version(db_session, fixture)
    csrf = login(api_client, fixture.owner.email)
    expires_at = datetime(2026, 12, 31, 15, 59, tzinfo=timezone.utc)
    body = task_body(fixture)
    body["expires_at"] = expires_at.isoformat()

    created = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets",
        headers={"X-CSRF-Token": csrf},
        json=body,
    )
    assert created.status_code == 200
    sheet = created.json()
    assert is_explicit_utc(sheet["versions"][0]["expires_at"])

    published = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets/{sheet['id']}/publish",
        headers={"X-CSRF-Token": csrf},
        json={"version_id": sheet["versions"][0]["id"]},
    )
    assert published.status_code == 200
    staff_sheet = api_client.get(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets/{sheet['id']}"
    ).json()
    assert is_explicit_utc(staff_sheet["expires_at"])
    assert is_explicit_utc(staff_sheet["versions"][0]["expires_at"])
    assert is_explicit_utc(staff_sheet["versions"][0]["published_at"])

    public = api_client.get(f"/api/public/tasks/{sheet['activity_code']}")
    assert public.status_code == 200
    public_expiry = public.json()["expires_at"]
    assert is_explicit_utc(public_expiry)
    assert datetime.fromisoformat(public_expiry.replace("Z", "+00:00")) == expires_at

    script = r"""
const assert = require('node:assert/strict');
const ui = require('./public/task-ui.js');
const sheet = JSON.parse(process.argv[1]);
assert.equal(Intl.DateTimeFormat().resolvedOptions().timeZone, 'Asia/Shanghai');
assert.equal(new Date(sheet.expires_at).toISOString(), '2026-12-31T15:59:00.000Z');
assert.equal(ui.mode(sheet, new Date('2026-12-31T15:58:00Z')), 'active');
assert.equal(ui.mode(sheet, new Date('2026-12-31T16:00:00Z')), 'expired');
"""
    env = {**os.environ, "TZ": "Asia/Shanghai"}
    result = subprocess.run(
        ["node", "-e", script, json.dumps(staff_sheet)],
        cwd=ROOT,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr


def test_task_api_normalizes_offset_expiry_to_utc_before_storage(
    api_client, db_session
):
    fixture = seed_org_roles(
        db_session,
        slug="task-offset-utc",
        password_hash=hash_password("safe-password"),
    )
    publish_valid_version(db_session, fixture)
    csrf = login(api_client, fixture.owner.email)
    expires_at = datetime(
        2030, 12, 31, 23, 59, tzinfo=timezone(timedelta(hours=8))
    )
    expected_utc = datetime(2030, 12, 31, 15, 59, tzinfo=timezone.utc)
    body = task_body(fixture)
    body["expires_at"] = expires_at.isoformat()

    created = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets",
        headers={"X-CSRF-Token": csrf},
        json=body,
    )
    assert created.status_code == 200
    sheet = created.json()
    version_id = sheet["versions"][0]["id"]
    assert sheet["versions"][0]["expires_at"] == "2030-12-31T15:59:00Z"

    db_session.expire_all()
    stored = db_session.get(TaskSheetVersion, version_id).expires_at
    if stored.tzinfo is not None:
        stored = stored.astimezone(timezone.utc).replace(tzinfo=None)
    assert stored == expected_utc.replace(tzinfo=None)

    published = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets/{sheet['id']}/publish",
        headers={"X-CSRF-Token": csrf},
        json={"version_id": version_id},
    )
    assert published.status_code == 200
    staff_sheet = api_client.get(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets/{sheet['id']}"
    ).json()
    assert staff_sheet["expires_at"] == "2030-12-31T15:59:00Z"
    assert staff_sheet["versions"][0]["expires_at"] == "2030-12-31T15:59:00Z"

    public = api_client.get(f"/api/public/tasks/{sheet['activity_code']}")
    assert public.status_code == 200
    assert public.json()["expires_at"] == "2030-12-31T15:59:00Z"

    script = r"""
const assert = require('node:assert/strict');
const ui = require('./public/task-ui.js');
const sheet = JSON.parse(process.argv[1]);
assert.equal(Intl.DateTimeFormat().resolvedOptions().timeZone, 'Asia/Shanghai');
assert.equal(ui.mode(sheet, new Date('2030-12-31T15:58:00Z')), 'active');
assert.equal(ui.mode(sheet, new Date('2030-12-31T16:00:00Z')), 'expired');
"""
    result = subprocess.run(
        ["node", "-e", script, json.dumps(staff_sheet)],
        cwd=ROOT,
        env={**os.environ, "TZ": "Asia/Shanghai"},
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr


def test_task_api_rejects_overlong_selected_question(api_client, db_session):
    fixture = seed_org_roles(
        db_session,
        slug="task-question-limit",
        password_hash=hash_password("safe-password"),
    )
    publish_valid_version(db_session, fixture)
    csrf = login(api_client, fixture.owner.email)
    body = task_body(fixture)
    body["items"][0]["selected_questions"] = ["问" * 201]

    response = api_client.post(
        f"/api/staff/orgs/{fixture.org.slug}/task-sheets",
        headers={"X-CSRF-Token": csrf},
        json=body,
    )

    assert response.status_code == 422
