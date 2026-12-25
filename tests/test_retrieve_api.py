from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_retrieve_api_returns_evidence_without_generating_an_answer() -> None:
    response = client.post(
        "/api/retrieve",
        json={"question": "标准轨距是多少毫米？", "top_k": 3},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "matched"
    assert payload["question"] == "标准轨距是多少毫米？"
    assert payload["results"][0]["document_id"] == "railway-basics"
    assert payload["results"][0]["sources"]
    assert "answer" not in payload


def test_retrieve_api_states_when_evidence_is_insufficient() -> None:
    response = client.post(
        "/api/retrieve",
        json={"question": "帮我查询明天的实时余票"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "insufficient_evidence"
    assert payload["results"] == []
    assert "资料不足" in payload["message"]


def test_retrieve_api_rejects_blank_question_and_excessive_top_k() -> None:
    blank_response = client.post("/api/retrieve", json={"question": "   "})
    top_k_response = client.post(
        "/api/retrieve",
        json={"question": "标准轨距是多少", "top_k": 6},
    )

    assert blank_response.status_code == 422
    assert top_k_response.status_code == 422


def test_model_question_answering_endpoint_is_not_part_of_stage_two() -> None:
    paths = TestClient(app).get("/openapi.json").json()["paths"]

    assert "/api/retrieve" in paths
    assert "/api/qa" not in paths
