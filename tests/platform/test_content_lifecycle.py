import pytest

from app.platform.content_service import (
    ReviewSeparationError,
    approve_and_publish,
    create_revision_from_published,
    restore_version_as_draft,
    submit_for_review,
    withdraw_version,
)
from tests.platform.factories import (
    create_draft_with_valid_source,
    publish_valid_version,
    seed_org_roles,
)


def test_editor_cannot_approve_own_version(db_session):
    fixture = seed_org_roles(db_session)
    version = create_draft_with_valid_source(db_session, fixture, fixture.editor.id)
    submit_for_review(db_session, fixture.org.id, version.id, fixture.editor.id)

    with pytest.raises(ReviewSeparationError):
        approve_and_publish(db_session, fixture.org.id, version.id, fixture.editor.id, "ok")


def test_published_version_is_immutable_and_edit_creates_new_draft(db_session):
    fixture = seed_org_roles(db_session)
    published = publish_valid_version(db_session, fixture)
    draft = create_revision_from_published(
        db_session,
        fixture.org.id,
        published.id,
        fixture.editor.id,
    )
    draft.body_json = {"public": {"title": "新版本", "body": "覆盖正文", "suggested_questions": []}}
    db_session.commit()

    db_session.refresh(published)
    assert published.body_json["public"]["body"] != "覆盖正文"
    assert draft.version_number == published.version_number + 1


def test_withdraw_keeps_history_and_clears_published_pointer(db_session):
    fixture = seed_org_roles(db_session)
    published = publish_valid_version(db_session, fixture)

    withdrawn = withdraw_version(
        db_session,
        fixture.org.id,
        published.id,
        fixture.reviewer.id,
        "展项整修",
    )

    assert withdrawn.state == "withdrawn"
    assert withdrawn.withdrawn_reason == "展项整修"
    assert fixture.exhibit.published_version_id is None
    assert published.body_json["public"]["body"]


def test_restore_creates_a_new_draft_without_mutating_history(db_session):
    fixture = seed_org_roles(db_session)
    published = publish_valid_version(db_session, fixture)
    withdraw_version(db_session, fixture.org.id, published.id, fixture.reviewer.id, "停用")

    restored = restore_version_as_draft(
        db_session,
        fixture.org.id,
        published.id,
        fixture.editor.id,
    )

    assert restored.id != published.id
    assert restored.state == "draft"
    assert restored.version_number == published.version_number + 1
    assert published.state == "withdrawn"
