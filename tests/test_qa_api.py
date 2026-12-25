from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient

from app.llm import ModelRequestError
from app.main import app, get_qa_service
from app.qa import QAService


@dataclass
class FakeModel:
    response: str = ""
    error: Exception | None = None
    calls: int = 0

    def complete(self, *, system_prompt: str, user_prompt: str) -> str:
        self.calls += 1
        if self.error:
            raise self.error
        return self.response


client = TestClient(app)


@pytest.fixture(autouse=True)
def clear_dependency_overrides():
    yield
    app.dependency_overrides.clear()


def use_model(model: FakeModel) -> None:
    app.dependency_overrides[get_qa_service] = lambda: QAService(model)


def test_qa_api_returns_answer_only_with_valid_evidence_citation() -> None:
    model = FakeModel(
        response='{"can_answer":true,"answer":"我国铁路采用的标准轨距是 1435 毫米[E1]。","citation_ids":["E1"]}'
    )
    use_model(model)

    response = client.post("/api/qa", json={"question": "我国标准轨距是多少毫米？"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "answered"
    assert payload["answer"].endswith("[E1]。")
    assert payload["citation_ids"] == ["E1"]
    assert payload["evidence"][0]["id"] == "railway-basics-01"
    assert payload["evidence"][0]["evidence_id"] == "E1"
    assert model.calls == 1


def test_qa_api_does_not_call_model_when_retrieval_gate_rejects() -> None:
    model = FakeModel(response="{}")
    use_model(model)

    response = client.post("/api/qa", json={"question": "帮我查询明天的实时余票"})

    assert response.status_code == 200
    assert response.json()["status"] == "insufficient_evidence"
    assert response.json()["answer"] is None
    assert model.calls == 0


def test_qa_api_hides_answer_when_model_citation_is_invalid() -> None:
    model = FakeModel(
        response='{"can_answer":true,"answer":"未经验证的答案[E8]。","citation_ids":["E8"]}'
    )
    use_model(model)

    response = client.post("/api/qa", json={"question": "我国标准轨距是多少毫米？"})

    assert response.status_code == 200
    assert response.json()["status"] == "unverified"
    assert response.json()["answer"] is None
    assert response.json()["evidence"]


def test_qa_api_reports_missing_model_configuration() -> None:
    app.dependency_overrides[get_qa_service] = lambda: QAService(None)

    response = client.post("/api/qa", json={"question": "我国标准轨距是多少毫米？"})

    assert response.status_code == 503
    assert "尚未配置" in response.json()["detail"]


def test_qa_api_converts_provider_failure_to_safe_error() -> None:
    use_model(FakeModel(error=ModelRequestError("internal secret must not leak")))

    response = client.post("/api/qa", json={"question": "我国标准轨距是多少毫米？"})

    assert response.status_code == 502
    assert "internal secret" not in response.text
    assert "模型服务暂时不可用" in response.json()["detail"]
