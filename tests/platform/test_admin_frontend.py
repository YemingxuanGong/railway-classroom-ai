from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


def test_admin_page_has_login_and_review_regions():
    client = TestClient(app)

    page = client.get("/admin")

    assert page.status_code == 200
    assert 'id="staff-login-form"' in page.text
    assert 'id="content-versions"' in page.text
    assert 'href="/register"' in page.text


def test_admin_assets_are_served_and_contain_no_secret_names():
    client = TestClient(app)

    css = client.get("/admin.css")
    script = client.get("/admin.js")
    task_ui_script = client.get("/task-ui.js")

    assert css.status_code == 200
    assert script.status_code == 200
    assert task_ui_script.status_code == 200
    assert "DeepSeek" not in script.text
    assert "LLM_API_KEY" not in script.text
    assert "DeepSeek" not in task_ui_script.text
    assert "LLM_API_KEY" not in task_ui_script.text


def test_admin_page_uses_catalog_selectors_instead_of_manual_ids():
    client = TestClient(app)
    page = client.get("/admin").text

    for selector_id in (
        'id="exhibition-create-form"',
        'id="exhibition-select"',
        'id="zone-create-form"',
        'id="zone-select"',
        'id="exhibit-select"',
        'id="version-select"',
        'id="source-options"',
    ):
        assert selector_id in page

    assert 'id="zone-id"' not in page
    assert 'id="version-id"' not in page
    assert 'id="review-version-id"' not in page
    assert 'id="source-ids"' not in page
    assert 'id="revise-button"' in page


def test_admin_script_uses_catalog_endpoints_and_source_checkboxes():
    client = TestClient(app)
    script = client.get("/admin.js").text

    assert "/exhibitions" in script
    assert "/zones" in script
    assert "/exhibits" in script
    assert "/versions/" in script
    assert "data-source-option" in script
    assert "selectedVersionId" in script
    assert "source-ids" not in script
    assert 'transition("revise"' in script


def test_admin_workspace_keeps_four_mode_questions_separate():
    client = TestClient(app)
    page = client.get("/admin").text
    script = client.get("/admin.js").text

    for mode in ("public", "student", "advanced", "teacher"):
        assert f'data-mode="{mode}" data-field="suggested-questions"' in page
    assert 'id="suggested-questions"' not in page
    assert 'data-field="suggested-questions"' in script
    assert "suggested_questions: parseCommaList(" in script


def test_env_example_and_runbook_document_production_config():
    root = Path(__file__).resolve().parents[2]
    env_example = (root / ".env.example").read_text(encoding="utf-8")
    runbook = (root / "docs" / "exhibition-admin-runbook.md").read_text(encoding="utf-8")

    assert "APP_ENV=" in env_example
    assert "DATABASE_URL=" in env_example
    assert "APP_ENV=production" in runbook
    assert "DATABASE_URL" in runbook


def test_admin_runbook_matches_catalog_selector_workflow():
    runbook = (
        Path(__file__).resolve().parents[2] / "docs" / "exhibition-admin-runbook.md"
    ).read_text(encoding="utf-8")

    assert "展馆与展区" in runbook
    assert "内容版本选择器" in runbook
    assert "勾选已审核来源" in runbook
    for obsolete_instruction in (
        "填写展区 ID",
        "用返回的版本 ID",
        "填写版本 ID",
        "绑定来源 ID",
    ):
        assert obsolete_instruction not in runbook


def test_admin_workspace_exposes_published_exhibit_qr_download():
    client = TestClient(app)
    script = client.get("/admin.js").text

    assert "下载二维码 SVG" in script
    assert "qr.svg" in script


def test_teacher_registration_page_and_assets_are_public():
    client = TestClient(app)

    page = client.get("/register")
    script = client.get("/register.js")
    stylesheet = client.get("/register.css")

    assert page.status_code == 200
    assert script.status_code == 200
    assert stylesheet.status_code == 200
    assert 'id="teacher-register-form"' in page.text
    assert 'id="register-email"' in page.text
    assert 'id="register-invite-code"' in page.text
    assert 'id="register-password-confirm"' in page.text
    assert 'minlength="10"' in page.text
    assert "/api/staff/auth/registration-info" in script.text
    assert "/api/staff/auth/register" in script.text
    assert "invite_code: inviteCodeInput.value" in script.text
    assert "role" not in script.text.split("body: JSON.stringify", 1)[1].split("}),", 1)[0]
    assert "LLM_API_KEY" not in script.text


def test_admin_workspace_exposes_owner_member_role_controls():
    client = TestClient(app)
    page = client.get("/admin").text
    script = client.get("/admin.js").text

    assert 'id="member-workspace"' in page
    assert 'id="member-list"' in page
    assert "成员与分权" in page
    assert 'currentRole !== "owner"' in script
    assert "/members" in script
    assert "ASSIGNABLE_MEMBER_ROLES" in script
    assert 'PATCH' not in page


def test_admin_page_contains_read_only_teacher_task_workspace():
    client = TestClient(app)
    page = client.get("/admin").text
    script = client.get("/admin.js").text

    for element_id in (
        'id="teacher-task-workspace"',
        'id="task-sheet-form"',
        'id="task-sheet-title"',
        'id="task-sheet-instructions"',
        'id="task-age-range"',
        'id="task-expires-at"',
        'id="task-exhibit-options"',
        'id="task-sheet-list"',
    ):
        assert element_id in page
    assert "/published-exhibits" in script
    assert "/task-sheets" in script
    assert "下载任务二维码" in script
    assert "不收集学生答案" in page
    assert 'name="student_answer"' not in page
    assert '<script src="/task-ui.js" defer></script>' in page
