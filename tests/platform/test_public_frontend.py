from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_public_exhibit_page_has_mobile_guide_contract() -> None:
    response = client.get("/exhibit/hunan-demo/pantograph")

    assert response.status_code == 200
    for element_id in (
        "mode-switcher",
        "mode-content",
        "suggested-questions",
        "question-input",
        "ask-button",
        "answer-region",
        "evidence-list",
        "feedback-form",
        "offline-banner",
        "retry-button",
        "privacy-note",
    ):
        assert f'id="{element_id}"' in response.text
    assert 'id="registration-form"' not in response.text
    assert "password" not in response.text.lower()


def test_public_exhibit_script_uses_safe_text_and_offline_cache() -> None:
    response = client.get("/exhibit.js")

    assert response.status_code == 200
    script = response.text
    assert "/api/public/ask" in script
    assert "/api/public/feedback" in script
    assert "localStorage" in script
    assert "textContent" in script
    assert "innerHTML" not in script
    assert "response.status === 404" in script
    assert "ExhibitCache.classifyLoadFailure" in script
    assert "MAX_FEEDBACK_PER_MINUTE" not in script
    assert 'feedbackStatus.textContent = "反馈提交失败' in script


def test_public_exhibit_assets_are_served() -> None:
    assert client.get("/exhibit.css").status_code == 200
    assert client.get("/exhibit.js").status_code == 200
    assert client.get("/exhibit-cache.js").status_code == 200
