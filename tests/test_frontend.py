from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_stage_two_page_contains_retrieval_form_and_results_region() -> None:
    page = client.get("/").text

    assert 'id="retrieval-form"' in page
    assert 'id="question-input"' in page
    assert 'id="results-list"' in page


def test_browser_script_calls_retrieval_api_but_not_model_api() -> None:
    script = client.get("/static/app.js").text

    assert "/api/retrieve" in script
    assert "/api/qa" not in script
