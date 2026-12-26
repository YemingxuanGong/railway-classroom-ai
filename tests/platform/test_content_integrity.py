import pytest
from sqlalchemy.exc import IntegrityError

from app.platform.content_service import (
    InvalidTransition,
    approve_and_publish,
    create_revision_from_published,
    submit_for_review,
)
from app.platform.models import ContentVersion, ImmutableSourceError
from tests.platform.factories import (
    add_valid_source,
    create_draft_with_valid_source,
    publish_valid_version,
    seed_org_roles,
)


def _empty_body():
    return {
        mode: {"title": "讲解", "body": "", "suggested_questions": []}
        for mode in ("public", "student", "advanced", "teacher")
    }


def test_revision_nested_edit_does_not_mutate_published_version(db_session):
    fixture = seed_org_roles(db_session)
    published = publish_valid_version(db_session, fixture)
    draft = create_revision_from_published(
        db_session,
        fixture.org.id,
        published.id,
        fixture.editor.id,
    )

    draft.body_json["public"]["body"] = "覆盖正文"
    db_session.commit()
    db_session.refresh(published)

    assert published.body_json["public"]["body"] == "public 讲解正文"


def test_stale_pending_version_cannot_overwrite_latest_published_flow(db_session):
    fixture = seed_org_roles(db_session)
    first = create_draft_with_valid_source(db_session, fixture, fixture.editor.id)
    submit_for_review(db_session, fixture.org.id, first.id, fixture.editor.id)

    second = ContentVersion(
        organization_id=fixture.org.id,
        exhibit_id=fixture.exhibit.id,
        version_number=2,
        state="draft",
        body_json={
            mode: {"title": "新版", "body": f"{mode} 新版正文", "suggested_questions": []}
            for mode in ("public", "student", "advanced", "teacher")
        },
        contains_ai_draft=False,
        created_by=fixture.editor.id,
    )
    second.sources.append(add_valid_source(db_session, fixture.org.id))
    db_session.add(second)
    db_session.flush()
    fixture.exhibit.latest_version_id = second.id
    db_session.commit()
    submit_for_review(db_session, fixture.org.id, second.id, fixture.editor.id)

    with pytest.raises(InvalidTransition):
        approve_and_publish(db_session, fixture.org.id, first.id, fixture.reviewer.id, "过期批准")

    db_session.refresh(first)
    assert first.state == "pending_review"


def test_duplicate_version_number_is_rejected_by_database(db_session):
    fixture = seed_org_roles(db_session)
    published = publish_valid_version(db_session, fixture)
    duplicate = ContentVersion(
        organization_id=fixture.org.id,
        exhibit_id=fixture.exhibit.id,
        version_number=published.version_number,
        state="draft",
        body_json=_empty_body(),
        contains_ai_draft=False,
        created_by=fixture.editor.id,
    )
    db_session.add(duplicate)

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_saved_source_record_cannot_be_modified(db_session):
    fixture = seed_org_roles(db_session)
    source = add_valid_source(db_session, fixture.org.id)
    db_session.commit()

    source.title = "被篡改的标题"
    with pytest.raises(ImmutableSourceError):
        db_session.commit()


def test_empty_body_is_rejected_at_submit(db_session):
    fixture = seed_org_roles(db_session)
    version = create_draft_with_valid_source(db_session, fixture, fixture.editor.id)
    version.body_json = _empty_body()
    db_session.commit()

    with pytest.raises(InvalidTransition):
        submit_for_review(db_session, fixture.org.id, version.id, fixture.editor.id)


def test_empty_body_is_rejected_at_approval(db_session):
    fixture = seed_org_roles(db_session)
    version = create_draft_with_valid_source(db_session, fixture, fixture.editor.id)
    version.body_json = _empty_body()
    version.state = "pending_review"
    version.submitted_by = fixture.editor.id
    db_session.commit()

    with pytest.raises(InvalidTransition):
        approve_and_publish(db_session, fixture.org.id, version.id, fixture.reviewer.id, "空内容")

    db_session.refresh(version)
    assert version.state == "pending_review"
