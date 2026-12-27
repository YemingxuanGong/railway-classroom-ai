from fastapi.testclient import TestClient

from app.main import app


def test_admin_stats_workspace_and_privacy_wording_are_present():
    client = TestClient(app)
    page = client.get("/admin").text

    for element_id in (
        'id="stats-workspace"',
        'id="stats-filter-form"',
        'id="stats-start-date"',
        'id="stats-end-date"',
        'id="stats-totals"',
        'id="stats-mode-usage"',
        'id="stats-feedback-types"',
        'id="stats-publication"',
        'id="stats-exhibits"',
    ):
        assert element_id in page
    assert "任务页面访问次数，不代表完成率，不记录学生答案。" in page
    assert "不保存问题原文、原始 IP、访客账号或学生个人信息" in page
    assert 'name="student_answer"' not in page


def test_admin_stats_script_uses_safe_dom_rendering_and_role_boundary():
    client = TestClient(app)
    script = client.get("/admin.js").text

    assert "/api/staff/orgs/${currentOrg}/stats" in script
    assert "任务页面访问次数" in script
    assert "当前已发布版本" in script
    assert "待审核版本" in script
    assert '["owner", "teacher", "reviewer"].includes(currentRole)' in script
    assert "innerHTML" not in script
    assert "completion_rate" not in script
    assert "student_answer" not in script
    assert "LLM_API_KEY" not in script
    assert "DeepSeek" not in script
