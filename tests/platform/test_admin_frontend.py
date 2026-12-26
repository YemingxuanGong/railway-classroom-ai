from fastapi.testclient import TestClient

from app.main import app


def test_admin_page_has_login_and_review_regions():
    client = TestClient(app)

    page = client.get("/admin")

    assert page.status_code == 200
    assert 'id="staff-login-form"' in page.text
    assert 'id="content-versions"' in page.text


def test_admin_assets_are_served_and_contain_no_secret_names():
    client = TestClient(app)

    css = client.get("/admin.css")
    script = client.get("/admin.js")

    assert css.status_code == 200
    assert script.status_code == 200
    assert "DeepSeek" not in script.text
    assert "LLM_API_KEY" not in script.text
