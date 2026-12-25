from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_markdown_document_is_split_by_section_and_returns_metadata() -> None:
    response = client.post(
        "/api/documents/parse",
        json={
            "filename": "实验线笔记.md",
            "title": "实验线笔记",
            "source_label": "学生课程笔记",
            "text": "# 实验线笔记\n\n## 线路用途\n青岚磁浮实验线用于课程观察。\n\n## 观察记录\n记录列车进出实验线的过程。",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["title"] == "实验线笔记"
    assert payload["source_label"] == "学生课程笔记"
    assert payload["category"] == "个人资料"
    assert len(payload["passages"]) == 2
    assert payload["passages"][0]["title"] == "线路用途"
    assert payload["passages"][0]["document_id"] == payload["document_id"]


def test_plain_text_is_split_into_bounded_passages() -> None:
    text = "铁路实验资料。" * 180
    response = client.post(
        "/api/documents/parse",
        json={
            "filename": "notes.txt",
            "title": "长文本笔记",
            "source_label": "自己整理",
            "text": text,
        },
    )

    assert response.status_code == 200
    passages = response.json()["passages"]
    assert len(passages) >= 2
    assert all(0 < len(passage["text"]) <= 900 for passage in passages)


def test_document_parser_rejects_unsupported_type_empty_text_and_large_file() -> None:
    wrong_type = client.post(
        "/api/documents/parse",
        json={"filename": "notes.pdf", "title": "笔记", "text": "内容"},
    )
    empty_text = client.post(
        "/api/documents/parse",
        json={"filename": "notes.txt", "title": "笔记", "text": "   "},
    )
    too_large = client.post(
        "/api/documents/parse",
        json={"filename": "large.txt", "title": "笔记", "text": "铁" * 100_001},
    )

    assert wrong_type.status_code == 400
    assert empty_text.status_code == 422
    assert too_large.status_code == 413
