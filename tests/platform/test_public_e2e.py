from dataclasses import dataclass
from datetime import timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.platform.db import get_session
from app.platform.models import Membership, MembershipRole, Organization, User
from app.platform.public_models import AnswerRecord, Feedback
from app.platform.public_router import get_public_model
from app.platform.retention import purge_expired_public_data
from app.platform.security import hash_password


@dataclass
class FakeModel:
    payload: str
    calls: int = 0
    model: str = "fake-deepseek"

    def complete(self, *, system_prompt: str, user_prompt: str) -> str:
        self.calls += 1
        return self.payload


def _login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/api/staff/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def _headers(csrf: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf}


def test_anonymous_visitor_flow_from_review_to_withdrawal(db_session, monkeypatch):
    password = "integration-password-123"
    organization = Organization(
        slug="hunan-e2e",
        name="湖南铁路装备科普虚拟展",
        license_status="active",
        daily_ai_quota=2,
        monthly_budget_cents=1000,
    )
    owner = User(email="owner-e2e@example.invalid", password_hash=hash_password(password))
    editor = User(email="editor-e2e@example.invalid", password_hash=hash_password(password))
    db_session.add_all([organization, owner, editor])
    db_session.flush()
    db_session.add_all(
        [
            Membership(organization_id=organization.id, user_id=owner.id, role=MembershipRole.OWNER.value),
            Membership(organization_id=organization.id, user_id=editor.id, role=MembershipRole.EDITOR.value),
        ]
    )
    db_session.commit()

    monkeypatch.setenv("ANONYMOUS_IDENTITY_SECRET", "e2e-public-secret")
    monkeypatch.setenv("PLATFORM_MONTHLY_BUDGET_CENTS", "100000")
    monkeypatch.delenv("TRUST_PROXY_HEADERS", raising=False)
    model = FakeModel(
        payload='{"can_answer":true,"answer":"受电弓用于从接触网取流[E1]。","citation_ids":["E1"]}'
    )

    def override_db():
        yield db_session

    app.dependency_overrides[get_session] = override_db
    app.dependency_overrides[get_public_model] = lambda: model
    editor_client = TestClient(app)
    owner_client = TestClient(app)
    visitor_client = TestClient(app)

    try:
        editor_csrf = _login(editor_client, editor.email, password)
        owner_csrf = _login(owner_client, owner.email, password)

        exhibition = editor_client.post(
            f"/api/staff/orgs/{organization.slug}/exhibitions",
            headers=_headers(editor_csrf),
            json={"slug": "main-hall", "title": "从机车到高铁"},
        ).json()
        zone = editor_client.post(
            f"/api/staff/orgs/{organization.slug}/exhibitions/{exhibition['id']}/zones",
            headers=_headers(editor_csrf),
            json={"slug": "power", "title": "机车动力"},
        ).json()
        version = editor_client.post(
            f"/api/staff/orgs/{organization.slug}/exhibits",
            headers=_headers(editor_csrf),
            json={"zone_id": zone["id"], "slug": "pantograph", "title": "受电弓"},
        ).json()
        source = owner_client.post(
            f"/api/staff/orgs/{organization.slug}/sources",
            headers=_headers(owner_csrf),
            json={
                "title": "受电弓教学资料",
                "publisher": "课程项目组",
                "url": "https://example.invalid/pantograph",
                "published_on": "2026-12-20",
                "accessed_on": "2026-12-27",
                "rights_basis": "项目自行编写，未收录第三方原文",
            },
        ).json()

        mode_body = "受电弓通过接触网取流，为电力机车提供电能。"
        modes = {
            mode: {
                "title": f"{mode} 受电弓讲解",
                "body": mode_body,
                "suggested_questions": ["受电弓的作用是什么？"],
            }
            for mode in ("public", "student", "advanced", "teacher")
        }
        updated = editor_client.put(
            f"/api/staff/orgs/{organization.slug}/versions/{version['id']}",
            headers=_headers(editor_csrf),
            json={"body_json": modes, "contains_ai_draft": False, "source_ids": [source["id"]]},
        )
        assert updated.status_code == 200, updated.text
        assert editor_client.post(
            f"/api/staff/orgs/{organization.slug}/versions/{version['id']}/submit",
            headers=_headers(editor_csrf),
        ).status_code == 200
        approved = owner_client.post(
            f"/api/staff/orgs/{organization.slug}/versions/{version['id']}/approve",
            headers=_headers(owner_csrf),
            json={"comment": "资料与正文审核通过"},
        )
        assert approved.status_code == 200, approved.text

        public_exhibit = visitor_client.get(
            f"/api/public/exhibits/{organization.slug}/pantograph"
        )
        assert public_exhibit.status_code == 200
        assert public_exhibit.json()["content_version"] == 1

        ask = {
            "org_slug": organization.slug,
            "exhibit_slug": "pantograph",
            "mode": "public",
            "question": "受电弓的作用是什么？",
        }
        first = visitor_client.post("/api/public/ask", json=ask)
        assert first.status_code == 200
        first_payload = first.json()
        assert first_payload["status"] == "answered"
        assert first_payload["scope"] == "exhibit"
        assert first_payload["citation_ids"] == ["E1"]
        assert first_payload["evidence"][0]["sources"][0]["id"] == source["id"]

        model.payload = '{"can_answer":true,"answer":"伪造引用[E99]。","citation_ids":["E99"]}'
        invalid = visitor_client.post("/api/public/ask", json=ask).json()
        assert invalid["status"] == "unverified"
        assert invalid["answer"] is None
        assert invalid["evidence"]

        exhausted = visitor_client.post("/api/public/ask", json=ask).json()
        assert exhausted["status"] == "quota_exhausted"
        assert exhausted["evidence"]
        assert model.calls == 2

        feedback_response = visitor_client.post(
            "/api/public/feedback",
            json={
                "answer_id": first_payload["answer_id"],
                "feedback_type": "content_error",
                "comment": "请核对图中标注",
            },
        )
        assert feedback_response.status_code == 200

        answer_record = db_session.get(AnswerRecord, first_payload["answer_id"])
        feedback = db_session.query(Feedback).filter_by(answer_id=answer_record.id).one()
        assert feedback.question_json == answer_record.question_json
        assert feedback.answer_json == answer_record.answer_json
        assert feedback.evidence_json == answer_record.evidence_json
        assert feedback.expires_at - feedback.created_at == timedelta(days=90)

        # 24 小时回答清理后，反馈仍保留自己的 90 天快照。
        answer_deadline = answer_record.expires_at
        if answer_deadline.tzinfo is None:
            answer_deadline = answer_deadline.replace(tzinfo=timezone.utc)
        result = purge_expired_public_data(
            db_session, now=answer_deadline + timedelta(seconds=1)
        )
        assert result.redacted_answers == 1
        db_session.refresh(answer_record)
        db_session.refresh(feedback)
        assert answer_record.question_json == {}
        assert answer_record.answer_json == {}
        assert answer_record.status == "expired"
        assert feedback.question_json["text"] == "受电弓的作用是什么？"
        assert "受电弓" in feedback.answer_json["text"]

        feedback_deadline = feedback.expires_at
        if feedback_deadline.tzinfo is None:
            feedback_deadline = feedback_deadline.replace(tzinfo=timezone.utc)
        expired = purge_expired_public_data(
            db_session, now=feedback_deadline + timedelta(seconds=1)
        )
        assert expired.deleted_feedback == 1
        assert db_session.get(Feedback, feedback.id) is None

        forbidden_columns = {"ip", "ip_address", "email", "user_id", "account_id"}
        assert forbidden_columns.isdisjoint(AnswerRecord.__table__.columns.keys())
        assert forbidden_columns.isdisjoint(Feedback.__table__.columns.keys())

        withdrawn = owner_client.post(
            f"/api/staff/orgs/{organization.slug}/versions/{version['id']}/withdraw",
            headers=_headers(owner_csrf),
            json={"reason": "展项维护"},
        )
        assert withdrawn.status_code == 200
        assert visitor_client.get(
            f"/api/public/exhibits/{organization.slug}/pantograph"
        ).status_code == 404
    finally:
        app.dependency_overrides.clear()
