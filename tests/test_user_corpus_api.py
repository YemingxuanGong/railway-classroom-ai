from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient

from app.main import app, get_qa_service
from app.qa import QAService


@dataclass
class FakeModel:
    def complete(self, *, system_prompt: str, user_prompt: str) -> str:
        return '{"can_answer":true,"answer":"青岚磁浮实验线用于课程观察[E1]。","citation_ids":["E1"]}'


client = TestClient(app)


@pytest.fixture(autouse=True)
def clear_dependency_overrides():
    yield
    app.dependency_overrides.clear()


def parsed_user_passages() -> list[dict]:
    response = client.post(
        "/api/documents/parse",
        json={
            "filename": "实验线.md",
            "title": "实验线笔记",
            "source_label": "学生课程笔记",
            "text": "## 线路用途\n青岚磁浮实验线用于课程观察和记录。",
        },
    )
    assert response.status_code == 200
    return response.json()["passages"]


def test_uploaded_passage_participates_in_retrieval_and_keeps_source_warning() -> None:
    passages = parsed_user_passages()
    response = client.post(
        "/api/retrieve",
        json={
            "question": "青岚磁浮实验线有什么用途？",
            "top_k": 3,
            "user_passages": passages,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "matched"
    assert payload["results"][0]["category"] == "个人资料"
    assert payload["results"][0]["document_title"] == "实验线笔记"
    assert payload["results"][0]["sources"][0]["title"] == "学生课程笔记"
    assert "来源未核实" in payload["results"][0]["sources"][0]["publisher"]


def test_uploaded_passage_can_be_used_as_qa_evidence() -> None:
    passages = parsed_user_passages()
    app.dependency_overrides[get_qa_service] = lambda: QAService(FakeModel())

    response = client.post(
        "/api/qa",
        json={
            "question": "青岚磁浮实验线有什么用途？",
            "user_passages": passages,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "answered"
    assert payload["evidence"][0]["category"] == "个人资料"
    assert payload["evidence"][0]["evidence_id"] == "E1"


def test_duplicate_user_passage_ids_are_rejected() -> None:
    passages = parsed_user_passages()
    response = client.post(
        "/api/retrieve",
        json={
            "question": "青岚磁浮实验线有什么用途？",
            "user_passages": [passages[0], passages[0]],
        },
    )

    assert response.status_code == 422
