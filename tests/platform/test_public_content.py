import copy

import pytest

from app.platform.content_service import (
    approve_and_publish,
    create_revision_from_published,
    submit_for_review,
    withdraw_version,
)
from app.platform.models import ImmutableSourceError, SourceRecord
from app.platform.public_service import (
    PublishedExhibitNotFound,
    build_reviewed_evidence,
    get_published_exhibit,
)
from tests.platform.factories import (
    create_draft_with_valid_source,
    publish_valid_version,
    seed_org_roles,
)


MODES = ("public", "student", "advanced", "teacher")


def publish_with_bodies(db, fixture, bodies):
    version = create_draft_with_valid_source(db, fixture)
    version.body_json = {
        mode: {
            "title": f"{mode} title",
            "body": bodies.get(mode, f"{mode} body"),
            "suggested_questions": [f"{mode} problem"],
        }
        for mode in MODES
    }
    db.commit()
    submit_for_review(db, fixture.org.id, version.id, fixture.editor.id)
    return approve_and_publish(
        db,
        fixture.org.id,
        version.id,
        fixture.reviewer.id,
        "approved",
    )


def test_published_exhibit_exposes_four_modes_and_bound_sources(db_session):
    fixture = seed_org_roles(db_session, slug="museum")
    version = publish_valid_version(db_session, fixture)

    view = get_published_exhibit(db_session, "museum", "exhibit-museum")

    assert view.organization.id == fixture.org.id
    assert view.exhibition.id == fixture.exhibition.id
    assert view.zone.id == fixture.zone.id
    assert view.exhibit.id == fixture.exhibit.id
    assert view.version.id == version.id
    assert tuple(view.modes) == MODES
    assert {source.id for source in view.sources} == {source.id for source in version.sources}


def test_draft_pending_and_withdrawn_versions_are_not_public(db_session):
    fixture = seed_org_roles(db_session, slug="museum")
    version = create_draft_with_valid_source(db_session, fixture)

    with pytest.raises(PublishedExhibitNotFound):
        get_published_exhibit(db_session, "museum", "exhibit-museum")

    submit_for_review(db_session, fixture.org.id, version.id, fixture.editor.id)
    with pytest.raises(PublishedExhibitNotFound):
        get_published_exhibit(db_session, "museum", "exhibit-museum")

    approve_and_publish(
        db_session,
        fixture.org.id,
        version.id,
        fixture.reviewer.id,
        "approved",
    )
    assert get_published_exhibit(db_session, "museum", "exhibit-museum").version.id == version.id

    withdraw_version(db_session, fixture.org.id, version.id, fixture.reviewer.id, "撤回")
    with pytest.raises(PublishedExhibitNotFound):
        get_published_exhibit(db_session, "museum", "exhibit-museum")


def test_organization_slug_prevents_cross_org_public_reads(db_session):
    organization_a = seed_org_roles(db_session, slug="org-a")
    organization_b = seed_org_roles(db_session, slug="org-b")
    organization_b.exhibit.slug = organization_a.exhibit.slug
    db_session.commit()
    publish_valid_version(db_session, organization_b)

    with pytest.raises(PublishedExhibitNotFound):
        get_published_exhibit(db_session, "org-a", organization_a.exhibit.slug)

    assert get_published_exhibit(
        db_session,
        "org-b",
        organization_b.exhibit.slug,
    ).organization.id == organization_b.org.id


def test_revision_draft_does_not_replace_current_published_version(db_session):
    fixture = seed_org_roles(db_session, slug="museum")
    published = publish_with_bodies(db_session, fixture, {"public": "旧已发布正文"})
    draft = create_revision_from_published(
        db_session,
        fixture.org.id,
        published.id,
        fixture.editor.id,
    )
    draft.body_json = copy.deepcopy(draft.body_json)
    draft.body_json["public"]["body"] = "未发布修订"
    db_session.commit()

    view = get_published_exhibit(db_session, "museum", "exhibit-museum")

    assert view.version.id == published.id
    assert view.modes["public"]["body"] == "旧已发布正文"


def test_reviewed_evidence_uses_requested_mode_and_public_fallback(db_session):
    fixture = seed_org_roles(db_session, slug="museum")
    version = publish_with_bodies(
        db_session,
        fixture,
        {
            "public": "大众正文",
            "student": "学生正文",
            "advanced": "深入正文",
            "teacher": "",
        },
    )

    view = get_published_exhibit(db_session, "museum", "exhibit-museum")
    student = build_reviewed_evidence(view, "student")
    teacher = build_reviewed_evidence(view, "teacher")

    assert len(student) == 1
    assert "学生正文" in student[0].passage.text
    assert "大众正文" not in student[0].passage.text
    assert len(teacher) == 1
    assert "大众正文" in teacher[0].passage.text
    assert teacher[0].passage.source_ids == tuple(source.id for source in view.sources)


def test_only_approved_bound_sources_are_public(db_session):
    fixture = seed_org_roles(db_session, slug="museum")
    version = publish_valid_version(db_session, fixture)
    pending = SourceRecord(
        organization_id=fixture.org.id,
        title="尚未审核来源",
        publisher="测试机构",
        url="https://example.invalid/pending",
        published_on="2026-01-01",
        accessed_on="2026-12-26",
        rights_basis="已说明",
        review_state="pending",
    )
    db_session.add(pending)
    db_session.flush()
    with pytest.raises(ImmutableSourceError):
        version.sources.append(pending)

    view = get_published_exhibit(db_session, "museum", "exhibit-museum")

    assert pending.id not in {source.id for source in view.sources}
