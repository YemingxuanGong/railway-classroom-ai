from fastapi.testclient import TestClient

from app.main import app, load_demo_document


client = TestClient(app)


def test_health_reports_stage_one_and_loaded_demo_document() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "railway-classroom-ai",
        "stage": "skeleton",
        "demo_document": {
            "id": "railway-basics",
            "title": "铁路基础知识示例",
            "loaded": True,
        },
    }


def test_demo_document_can_be_read() -> None:
    document = load_demo_document()

    assert document.title == "铁路基础知识示例"
    assert "标准轨距" in document.text
    assert len(document.text) > 100


def test_home_page_contains_the_stage_one_interface() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "铁路小课堂" in response.text
    assert "/styles.css" in response.text
    assert "/app.js" in response.text


def test_frontend_assets_are_served() -> None:
    style_response = client.get("/styles.css")
    script_response = client.get("/app.js")
    storage_response = client.get("/storage.js")

    assert style_response.status_code == 200
    assert script_response.status_code == 200
    assert storage_response.status_code == 200
    assert "text/css" in style_response.headers["content-type"]
    assert "javascript" in script_response.headers["content-type"]
    assert "javascript" in storage_response.headers["content-type"]
