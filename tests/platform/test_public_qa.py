from dataclasses import dataclass

from app.corpus import Passage
from app.llm import ModelNotConfigured, ModelRequestError
from app.platform.models import (
    ContentVersion,
    Exhibit,
    Exhibition,
    Organization,
    Zone,
)
from app.platform.public_qa import EvidencePlan, VisitorQuestion, answer_public_question
from app.platform.public_models import AnswerRecord, UsageCounter
from app.retrieval import SearchResult


def _passage(text="我国铁路采用的标准轨距是1435毫米。"):
    return Passage(
        id="published:exhibit-1:version-1:public",
        document_id="exhibit-1",
        document_title="受电弓",
        title="大众讲解",
        category="展项讲解",
        text=text,
        source_ids=("source-1",),
    )


def _plan(
    evidence=None,
    scope="exhibit",
    organization_id="org-1",
    exhibit_id="exhibit-1",
    content_version_id="version-1",
):
    return EvidencePlan(
        scope=scope,
        evidence=tuple(evidence or [SearchResult(_passage(), 1.0, ("标准轨距",))]),
        organization_id=organization_id,
        exhibit_id=exhibit_id,
        content_version_id=content_version_id,
    )


class FakeModel:
    def __init__(self, payload=None, error=None):
        self.payload = payload or (
            '{"can_answer":true,"answer":"我国铁路采用标准轨距1435毫米[E1]。",'
            '"citation_ids":["E1"]}'
        )
        self.error = error
        self.calls = 0
        self.model = "mock-model"

    def complete(self, *, system_prompt, user_prompt):
        self.calls += 1
        if self.error:
            raise self.error
        return self.payload


class FakeQuota:
    def __init__(self, allow=True):
        self.allow = allow
        self.reservations = []
        self.calls = 0

    def reserve_ai_call(self, db, organization_id):
        self.calls += 1
        if not self.allow:
            return None
        reservation = FakeReservation()
        self.reservations.append(reservation)
        return reservation


class FakeReservation:
    def __init__(self):
        self.consumed = False
        self.released = False

    def consume(self):
        self.consumed = True

    def release(self):
        self.released = True


def _organization(db):
    org = Organization(slug="demo", name="演示机构")
    db.add(org)
    db.commit()
    return org


def _published_exhibit(db):
    org = _organization(db)
    exhibition = Exhibition(
        organization_id=org.id, slug="machines", title="湖南铁路装备展"
    )
    db.add(exhibition)
    db.flush()
    zone = Zone(
        organization_id=org.id,
        exhibition_id=exhibition.id,
        slug="power",
        title="机车动力",
    )
    db.add(zone)
    db.flush()
    exhibit = Exhibit(
        organization_id=org.id,
        zone_id=zone.id,
        slug="pantograph",
        title="受电弓",
    )
    db.add(exhibit)
    db.flush()
    version = ContentVersion(
        organization_id=org.id,
        exhibit_id=exhibit.id,
        version_number=1,
        state="published",
        body_json={"public": {"title": "大众讲解", "body": "受电弓从接触网取电。"}},
        created_by="someone",
    )
    db.add(version)
    db.flush()
    exhibit.published_version_id = version.id
    exhibit.latest_version_id = version.id
    db.commit()
    return org, exhibit, version


def test_answered_question_saves_short_lived_answer_record(db_session, monkeypatch):
    organization, exhibit, version = _published_exhibit(db_session)
    passage = Passage(
        id=f"published:{exhibit.id}:{version.id}:public",
        document_id=exhibit.id,
        document_title=exhibit.title,
        title="大众讲解",
        category="展项讲解",
        text="我国铁路采用的标准轨距是1435毫米。",
        source_ids=("source-1",),
    )
    monkeypatch.setattr(
        "app.platform.public_qa.plan_evidence",
        lambda _db, question: EvidencePlan(
            scope="exhibit",
            evidence=(SearchResult(passage, 1.0, ("标准轨距",)),),
            organization_id=organization.id,
            exhibit_id=exhibit.id,
            content_version_id=version.id,
        ),
    )
    model = FakeModel()
    quota = FakeQuota()

    result = answer_public_question(
        db_session,
        VisitorQuestion("demo", "pantograph", "public", "标准轨距是多少？"),
        model,
        quota,
    )

    assert result.status == "answered"
    assert result.answer_id
    assert result.citation_ids == ("E1",)
    assert result.evidence
    assert quota.reservations[0].consumed is True
    answer = db_session.query(AnswerRecord).one()
    usage = db_session.query(UsageCounter).one()
    assert answer.exhibit_id == exhibit.id
    assert answer.content_version_id == version.id
    assert usage.retrieval_calls == 1
    assert usage.ai_calls == 1


def test_collection_fallback_answer_is_attributed_to_requested_exhibit(
    db_session, monkeypatch
):
    organization, exhibit, version = _published_exhibit(db_session)
    fallback_passage = Passage(
        id="published:other-exhibit:other-version:public",
        document_id="other-exhibit",
        document_title="其他展项",
        title="大众讲解",
        category="展项讲解",
        text="我国铁路采用的标准轨距是1435毫米。",
        source_ids=("source-2",),
    )
    monkeypatch.setattr(
        "app.platform.public_qa.plan_evidence",
        lambda _db, question: EvidencePlan(
            scope="collection",
            evidence=(SearchResult(fallback_passage, 1.0, ("标准轨距",)),),
            organization_id=organization.id,
            exhibit_id=exhibit.id,
            content_version_id=version.id,
        ),
    )

    answer_public_question(
        db_session,
        VisitorQuestion("demo", "pantograph", "public", "标准轨距是多少？"),
        FakeModel(),
        FakeQuota(),
    )

    answer = db_session.query(AnswerRecord).one()
    assert answer.exhibit_id == exhibit.id
    assert answer.content_version_id == version.id
    stored_evidence = answer.evidence_json[0]
    assert stored_evidence["document_id"] == "other-exhibit"


def test_model_failure_preserves_evidence_and_releases_reservation(db_session, monkeypatch):
    organization = _organization(db_session)
    monkeypatch.setattr(
        "app.platform.public_qa.plan_evidence",
        lambda _db, question: _plan(organization_id=organization.id),
    )
    model = FakeModel(error=ModelRequestError("provider down"))
    quota = FakeQuota()

    result = answer_public_question(
        db_session,
        VisitorQuestion("demo", "pantograph", "public", "标准轨距是多少？"),
        model,
        quota,
    )

    assert result.status == "model_unavailable"
    assert result.evidence
    assert result.answer is None
    assert quota.reservations[0].released is True


def test_missing_model_does_not_reserve_quota(db_session, monkeypatch):
    organization = _organization(db_session)
    monkeypatch.setattr(
        "app.platform.public_qa.plan_evidence",
        lambda _db, question: _plan(organization_id=organization.id),
    )
    quota = FakeQuota()

    result = answer_public_question(
        db_session,
        VisitorQuestion("demo", "pantograph", "public", "标准轨距是多少？"),
        None,
        quota,
    )

    assert result.status == "model_unavailable"
    assert quota.calls == 0
    assert db_session.query(UsageCounter).one().retrieval_calls == 1


def test_not_configured_model_releases_reservation(db_session, monkeypatch):
    organization = _organization(db_session)
    monkeypatch.setattr(
        "app.platform.public_qa.plan_evidence",
        lambda _db, question: _plan(organization_id=organization.id),
    )
    quota = FakeQuota()

    result = answer_public_question(
        db_session,
        VisitorQuestion("demo", "pantograph", "public", "标准轨距是多少？"),
        FakeModel(error=ModelNotConfigured("not configured")),
        quota,
    )

    assert result.status == "model_unavailable"
    assert quota.reservations[0].released is True
    usage = db_session.query(UsageCounter).one()
    assert usage.retrieval_calls == 1
    assert usage.ai_calls == 0


def test_invalid_citation_hides_answer_and_consumes_call(db_session, monkeypatch):
    organization = _organization(db_session)
    monkeypatch.setattr(
        "app.platform.public_qa.plan_evidence",
        lambda _db, question: _plan(organization_id=organization.id),
    )
    model = FakeModel(
        '{"can_answer":true,"answer":"未经验证[E9]。","citation_ids":["E9"]}'
    )
    quota = FakeQuota()

    result = answer_public_question(
        db_session,
        VisitorQuestion("demo", "pantograph", "public", "标准轨距是多少？"),
        model,
        quota,
    )

    assert result.status == "unverified"
    assert result.answer is None
    assert quota.reservations[0].consumed is True
    usage = db_session.query(UsageCounter).one()
    assert usage.retrieval_calls == 1
    assert usage.ai_calls == 1


def test_quota_exhausted_never_calls_model(db_session, monkeypatch):
    organization = _organization(db_session)
    monkeypatch.setattr(
        "app.platform.public_qa.plan_evidence",
        lambda _db, question: _plan(organization_id=organization.id),
    )
    model = FakeModel()
    quota = FakeQuota(allow=False)

    result = answer_public_question(
        db_session,
        VisitorQuestion("demo", "pantograph", "public", "标准轨距是多少？"),
        model,
        quota,
    )

    assert result.status == "quota_exhausted"
    assert model.calls == 0


def test_moderation_blocks_before_evidence_or_model(db_session, monkeypatch):
    called = {"plan": False}

    def plan_spy(_db, question):
        called["plan"] = True
        return _plan(organization_id="org-1")

    monkeypatch.setattr("app.platform.public_qa.plan_evidence", plan_spy)
    model = FakeModel()

    result = answer_public_question(
        db_session,
        VisitorQuestion("demo", "pantograph", "public", "怎样进入铁路信号系统的后台？"),
        model,
    )

    assert result.status == "moderation_blocked"
    assert called["plan"] is False
    assert model.calls == 0


def test_no_evidence_returns_insufficient_without_model(db_session, monkeypatch):
    organization = _organization(db_session)
    monkeypatch.setattr(
        "app.platform.public_qa.plan_evidence",
        lambda _db, question: _plan(
            evidence=(), scope="unavailable", organization_id=organization.id
        ),
    )
    model = FakeModel()

    result = answer_public_question(
        db_session,
        VisitorQuestion("demo", "pantograph", "public", "这个展项讲了什么？"),
        model,
    )

    assert result.status == "insufficient_evidence"
    assert model.calls == 0
    usage = db_session.query(UsageCounter).one()
    assert usage.retrieval_calls == 1
    assert usage.no_result_count == 1
    assert usage.evidence_miss_count == 1
    assert usage.model_no_result_count == 0


def test_model_insufficient_evidence_is_counted_separately(db_session, monkeypatch):
    organization = _organization(db_session)
    monkeypatch.setattr(
        "app.platform.public_qa.plan_evidence",
        lambda _db, question: _plan(organization_id=organization.id),
    )
    model = FakeModel('{"can_answer":false}')

    result = answer_public_question(
        db_session,
        VisitorQuestion("demo", "pantograph", "public", "这个展项为什么这样设计？"),
        model,
    )

    assert result.status == "insufficient_evidence"
    usage = db_session.query(UsageCounter).one()
    assert usage.retrieval_calls == 1
    assert usage.ai_calls == 1
    assert usage.no_result_count == 1
    assert usage.evidence_miss_count == 0
    assert usage.model_no_result_count == 1
