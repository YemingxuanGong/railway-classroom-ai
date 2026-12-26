from html.parser import HTMLParser

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


class IdCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        attributes = dict(attrs)
        if "id" in attributes:
            self.ids.append(attributes["id"])


def test_page_contains_retrieval_form_and_answer_region() -> None:
    page = client.get("/").text

    assert 'id="retrieval-form"' in page
    assert 'id="question-input"' in page
    assert 'id="results-list"' in page
    assert 'id="qa-button"' in page
    assert 'id="answer-panel"' in page


def test_browser_script_calls_both_retrieval_and_qa_apis() -> None:
    script = client.get("/app.js").text

    assert "/api/retrieve" in script
    assert "/api/qa" in script
    assert "/api/documents/parse" in script
    assert "user_passages" in script


def test_page_contains_local_document_upload_controls() -> None:
    page = client.get("/").text

    assert 'src="/storage.js"' in page
    assert 'id="upload-form"' in page
    assert 'id="file-input"' in page
    assert 'id="uploaded-documents"' in page
    assert "招聘专业" in page


def test_indexeddb_storage_script_exposes_expected_operations() -> None:
    script = client.get("/storage.js").text

    assert "indexedDB.open" in script
    assert "listDocuments" in script
    assert "saveDocument" in script
    assert "deleteDocument" in script


def test_page_element_ids_are_unique() -> None:
    collector = IdCollector()
    collector.feed(client.get("/").text)

    duplicates = sorted({item for item in collector.ids if collector.ids.count(item) > 1})
    assert duplicates == []
