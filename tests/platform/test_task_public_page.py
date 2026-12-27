from fastapi.testclient import TestClient

from app.main import app


def test_public_task_page_and_assets_are_served():
    client = TestClient(app)

    page = client.get("/task/example-code")
    css = client.get("/task.css")
    script = client.get("/task.js")

    assert page.status_code == 200
    assert "研学任务单" in page.text
    assert css.status_code == 200
    assert script.status_code == 200
    assert client.get("/manifest.webmanifest").status_code == 200
    assert client.get("/sw.js").status_code == 200


def test_task_page_is_read_only_and_has_no_student_identity_fields():
    client = TestClient(app)
    page = client.get("/task/example-code").text
    script = client.get("/task.js").text

    assert "不提交答案" in page
    assert "不记录个人成绩" in page
    assert "student-name" not in page
    assert "innerHTML" not in script
    assert "/api/public/tasks/" in script
    assert 'id="offline-banner"' in page
    assert 'id="task-retry"' in page
    assert '<script src="/offline-cache.js" defer></script>' in page
    assert "OfflineCache.registerServiceWorker(navigator)" in script
    assert "X-Railway-Cache" in script
    assert "innerHTML" not in script
    assert "localStorage" in script
