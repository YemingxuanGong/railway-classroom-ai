from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.platform.db import get_session
from app.platform.models import Membership, MembershipRole, User
from app.platform.public_router import get_public_model
from app.platform.security import hash_password
from app.platform.stats_service import (
    increment_exhibit_visit,
    increment_feedback_type_counter,
    increment_mode_usage,
)
from tests.platform.factories import publish_valid_version, seed_org_roles


@pytest.fixture
def stats_api(db_session, monkeypatch):
    monkeypatch.setenv("ANONYMOUS_IDENTITY_SECRET", "stats-api-secret")
    monkeypatch.setenv("PLATFORM_MONTHLY_BUDGET_CENTS", "100000")

    class FakeModel:
        model = "fake-deepseek"
        calls = 0

        def complete(self, *, system_prompt, user_prompt):
            self.calls += 1
            return (
                '{"can_answer":true,"answer":"这是已审核的大众讲解[E1]。",'
                '"citation_ids":["E1"]}'
            )

    model = FakeModel()

    def override_db():
        yield db_session

    app.dependency_overrides[get_session] = override_db
    app.dependency_overrides[get_public_model] = lambda: model
    with TestClient(app) as client:
        yield client, db_session, model
    app.dependency_overrides.clear()


def login(client, email: str) -> str:
    response = client.post(
        "/api/staff/auth/login",
        json={"email": email, "password": "safe-password"},
    )
    assert response.status_code == 200
    return response.json()["csrf_token"]


def _add_teacher(db, fixture) -> User:
    teacher = User(
        email=f"teacher-{fixture.org.slug}@example.invalid",
        password_hash=hash_password("safe-password"),
    )
    db.add(teacher)
    db.flush()
    db.add(
        Membership(
            organization_id=fixture.org.id,
            user_id=teacher.id,
            role=MembershipRole.TEACHER.value,
        )
    )
    db.commit()
    return teacher


def test_stats_api_roles_and_organization_isolation(stats_api):
    client, db, _ = stats_api
    first = seed_org_roles(
        db, slug="stats-roles-a", password_hash=hash_password("safe-password")
    )
    second = seed_org_roles(
        db, slug="stats-roles-b", password_hash=hash_password("safe-password")
    )
    publish_valid_version(db, first)
    teacher = _add_teacher(db, first)

    login(client, first.owner.email)
    owner_response = client.get(f"/api/staff/orgs/{first.org.slug}/stats")
    assert owner_response.status_code == 200
    assert owner_response.json()["organization_id"] == first.org.id

    login(client, teacher.email)
    assert client.get(f"/api/staff/orgs/{first.org.slug}/stats").status_code == 200

    login(client, first.reviewer.email)
    assert client.get(f"/api/staff/orgs/{first.org.slug}/stats").status_code == 200

    login(client, first.editor.email)
    assert client.get(f"/api/staff/orgs/{first.org.slug}/stats").status_code == 403

    login(client, first.owner.email)
    cross_org = client.get(f"/api/staff/orgs/{second.org.slug}/stats")
    assert cross_org.status_code == 404
    assert second.org.id not in cross_org.text

    client.cookies.clear()
    unauthenticated = client.get(f"/api/staff/orgs/{first.org.slug}/stats")
    assert unauthenticated.status_code == 404


def test_stats_api_filters_dates_and_rejects_invalid_ranges(stats_api):
    client, db, _ = stats_api
    fixture = seed_org_roles(
        db, slug="stats-dates", password_hash=hash_password("safe-password")
    )
    publish_valid_version(db, fixture)
    increment_exhibit_visit(
        db,
        fixture.org.id,
        fixture.exhibit.id,
        now=datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc),
    )
    increment_exhibit_visit(
        db,
        fixture.org.id,
        fixture.exhibit.id,
        now=datetime(2026, 12, 29, 9, 0, tzinfo=timezone.utc),
    )
    db.commit()
    login(client, fixture.owner.email)

    selected = client.get(
        f"/api/staff/orgs/{fixture.org.slug}/stats",
        params={"start_date": "2026-12-28", "end_date": "2026-12-28"},
    )
    assert selected.status_code == 200
    assert selected.json()["totals"]["exhibit_visits"] == 1
    assert selected.json()["start_date"] == "2026-12-28"

    assert client.get(
        f"/api/staff/orgs/{fixture.org.slug}/stats",
        params={"start_date": "not-a-date"},
    ).status_code == 422
    assert client.get(
        f"/api/staff/orgs/{fixture.org.slug}/stats",
        params={"start_date": "2026-12-29", "end_date": "2026-12-28"},
    ).status_code == 422
    assert client.get(
        f"/api/staff/orgs/{fixture.org.slug}/stats",
        params={"start_date": "2025-01-01", "end_date": "2026-01-02"},
    ).status_code == 422


def test_public_events_update_anonymous_aggregate_stats(stats_api):
    client, db, _ = stats_api
    fixture = seed_org_roles(
        db, slug="stats-public-events", password_hash=hash_password("safe-password")
    )
    publish_valid_version(db, fixture)

    exhibit_response = client.get(
        f"/api/public/exhibits/{fixture.org.slug}/{fixture.exhibit.slug}"
    )
    assert exhibit_response.status_code == 200
    assert client.get(
        f"/api/public/exhibits/{fixture.org.slug}/{fixture.exhibit.slug}"
    ).status_code == 200

    answer = client.post(
        "/api/public/ask",
        json={
            "org_slug": fixture.org.slug,
            "exhibit_slug": fixture.exhibit.slug,
            "mode": "student",
            "question": "student 讲解正文是什么？",
        },
    )
    assert answer.status_code == 200
    assert answer.json()["status"] == "answered"
    feedback = client.post(
        "/api/public/feedback",
        json={
            "answer_id": answer.json()["answer_id"],
            "feedback_type": "helpful",
            "comment": "",
        },
    )
    assert feedback.status_code == 200

    login(client, fixture.owner.email)
    stats = client.get(f"/api/staff/orgs/{fixture.org.slug}/stats")
    assert stats.status_code == 200
    payload = stats.json()
    assert payload["totals"]["exhibit_visits"] == 2
    assert payload["totals"]["ai_calls"] == 1
    assert payload["totals"]["retrieval_calls"] == 1
    assert payload["totals"]["feedback_count"] == 1
    assert payload["mode_usage"]["student"] == 1
    assert payload["feedback_types"]["helpful"] == 1
    assert payload["exhibits"][0]["modes"]["student"] == 1
    for forbidden in (
        "question_text",
        "question_json",
        "ip_address",
        "email",
        "student_name",
        "student_answer",
        "completion_rate",
    ):
        assert forbidden not in stats.text


def test_stats_write_failure_does_not_break_public_exhibit_or_question(stats_api, monkeypatch):
    import app.platform.public_router as public_router

    client, db, _ = stats_api
    fixture = seed_org_roles(
        db, slug="stats-write-failure", password_hash=hash_password("safe-password")
    )
    publish_valid_version(db, fixture)

    def fail(*args, **kwargs):
        raise RuntimeError("statistics storage unavailable")

    monkeypatch.setattr(public_router, "increment_exhibit_visit", fail)
    monkeypatch.setattr(public_router, "increment_mode_usage", fail)

    exhibit = client.get(
        f"/api/public/exhibits/{fixture.org.slug}/{fixture.exhibit.slug}"
    )
    assert exhibit.status_code == 200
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
    assert answer.json()["status"] == "answered"
