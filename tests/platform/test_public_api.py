from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.platform.db import get_session
from app.platform.public_models import Feedback
from app.platform.public_router import get_public_model
from tests.platform.factories import publish_valid_version, seed_org_roles


@dataclass
class FakeModel:
    payload: str = (
        '{"can_answer":true,"answer":"这是已审核的大众讲解[E1]。",'
        '"citation_ids":["E1"]}'
    )
    calls: int = 0

    model = "fake-deepseek"

    def complete(self, *, system_prompt: str, user_prompt: str) -> str:
        self.calls += 1
        return self.payload


@pytest.fixture
def public_api(db_session, monkeypatch):
    model = FakeModel()
    monkeypatch.setenv("ANONYMOUS_IDENTITY_SECRET", "public-test-secret")
    monkeypatch.setenv("PLATFORM_MONTHLY_BUDGET_CENTS", "100000")

    def override_db():
        yield db_session

    app.dependency_overrides[get_session] = override_db
    app.dependency_overrides[get_public_model] = lambda: model
    with TestClient(app) as client:
        yield client, model, db_session
    app.dependency_overrides.clear()


def test_public_exhibit_api_returns_only_published_modes_and_sources(public_api):
    client, _, db = public_api
    fixture = seed_org_roles(db, slug="demo")
    publish_valid_version(db, fixture)

    response = client.get(f"/api/public/exhibits/{fixture.org.slug}/{fixture.exhibit.slug}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["exhibit"]["slug"] == fixture.exhibit.slug
    assert payload["content_version"] == 1
    assert set(payload["modes"]) == {"public", "student", "advanced", "teacher"}
    assert payload["sources"][0]["title"] == "公开科普资料"


def test_draft_exhibit_is_uniformly_hidden(public_api):
    client, _, db = public_api
    fixture = seed_org_roles(db, slug="demo")

    response = client.get(f"/api/public/exhibits/{fixture.org.slug}/{fixture.exhibit.slug}")

    assert response.status_code == 404
    assert response.json()["detail"] == "公开内容不存在"


def test_visitor_can_ask_and_submit_anonymous_feedback(public_api):
    client, model, db = public_api
    fixture = seed_org_roles(db, slug="demo")
    publish_valid_version(db, fixture)

    answer = client.post(
        "/api/public/ask",
        json={
            "org_slug": fixture.org.slug,
            "exhibit_slug": fixture.exhibit.slug,
            "mode": "public",
            "question": "public 讲解正文是什么？",
        },
    )

    assert answer.status_code == 200
    payload = answer.json()
    assert payload["status"] == "answered"
    assert payload["answer_id"]
    assert payload["citation_ids"] == ["E1"]
    assert payload["evidence"][0]["title"] == "讲解"
    assert model.calls == 1

    feedback = client.post(
        "/api/public/feedback",
        json={
            "answer_id": payload["answer_id"],
            "feedback_type": "helpful",
            "comment": "",
        },
    )
    assert feedback.status_code == 200
    assert db.query(Feedback).count() == 1


def test_model_unavailable_keeps_evidence_and_hides_answer(public_api):
    client, _, db = public_api
    app.dependency_overrides[get_public_model] = lambda: None
    fixture = seed_org_roles(db, slug="demo")
    publish_valid_version(db, fixture)

    response = client.post(
        "/api/public/ask",
        json={
            "org_slug": fixture.org.slug,
            "exhibit_slug": fixture.exhibit.slug,
            "mode": "public",
            "question": "public 讲解正文是什么？",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "model_unavailable"
    assert payload["answer"] is None
    assert payload["evidence"]


def test_model_unavailable_does_not_consume_anonymous_ai_rate_gate(public_api, monkeypatch):
    import app.platform.public_router as router_module

    client, _, db = public_api
    app.dependency_overrides[get_public_model] = lambda: None
    fixture = seed_org_roles(db, slug="demo-no-ai-rate")
    publish_valid_version(db, fixture)
    actions = []
    original = router_module.check_public_rate

    def spy(db_arg, identity, action, **kwargs):
        actions.append(action)
        return original(db_arg, identity, action, **kwargs)

    monkeypatch.setattr(router_module, "check_public_rate", spy)
    response = client.post(
        "/api/public/ask",
        json={
            "org_slug": fixture.org.slug,
            "exhibit_slug": fixture.exhibit.slug,
            "mode": "public",
            "question": "public 讲解正文是什么？",
        },
    )

    assert response.json()["status"] == "model_unavailable"
    assert actions == ["retrieval"]


def test_ask_for_unknown_or_unpublished_exhibit_returns_404_before_rate_or_model(public_api):
    client, _, _ = public_api

    response = client.post(
        "/api/public/ask",
        json={
            "org_slug": "missing-org",
            "exhibit_slug": "missing-exhibit",
            "mode": "public",
            "question": "这是什么？",
        },
    )

    assert response.status_code == 404


def test_invalid_feedback_target_returns_404(public_api):
    client, _, _ = public_api
    response = client.post(
        "/api/public/feedback",
        json={"answer_id": "missing", "feedback_type": "helpful"},
    )
    assert response.status_code == 404


def test_feedback_endpoint_is_rate_limited(public_api, monkeypatch):
    import app.platform.quota as quota_module

    client, _, db = public_api
    monkeypatch.setattr(quota_module, "MAX_FEEDBACK_PER_MINUTE", 1)
    fixture = seed_org_roles(db, slug="demo")
    publish_valid_version(db, fixture)
    answer = client.post(
        "/api/public/ask",
        json={
            "org_slug": fixture.org.slug,
            "exhibit_slug": fixture.exhibit.slug,
            "mode": "public",
            "question": "public 讲解正文是什么？",
        },
    ).json()
    body = {
        "answer_id": answer["answer_id"],
        "feedback_type": "helpful",
        "comment": "",
    }

    assert client.post("/api/public/feedback", json=body).status_code == 200
    assert client.post("/api/public/feedback", json=body).status_code == 429
