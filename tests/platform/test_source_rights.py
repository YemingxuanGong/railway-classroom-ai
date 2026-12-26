import pytest

from app.platform.content_service import (
    PermissionDenied,
    SourceReadinessError,
    approve_and_publish,
    mark_conflicting_sources,
)
from app.platform.models import Membership, MembershipRole, User
from tests.platform.factories import (
    add_valid_source,
    create_pending_version_with_source,
    create_pending_version_with_source_url,
    seed_org_roles,
)


def test_source_without_rights_basis_blocks_publication(db_session):
    fixture = seed_org_roles(db_session)
    version = create_pending_version_with_source(db_session, fixture, rights_basis="")

    with pytest.raises(SourceReadinessError):
        approve_and_publish(db_session, fixture.org.id, version.id, fixture.reviewer.id, "通过")


def test_placeholder_rights_basis_blocks_publication(db_session):
    fixture = seed_org_roles(db_session)
    version = create_pending_version_with_source(db_session, fixture, rights_basis="未知")

    with pytest.raises(SourceReadinessError):
        approve_and_publish(db_session, fixture.org.id, version.id, fixture.reviewer.id, "通过")


def test_reviewer_can_mark_two_sources_as_conflicting(db_session):
    fixture = seed_org_roles(db_session)
    source_a = add_valid_source(db_session, fixture.org.id)
    source_b = add_valid_source(db_session, fixture.org.id)

    group = mark_conflicting_sources(
        db_session,
        fixture.org.id,
        [source_a.id, source_b.id],
        fixture.reviewer.id,
        "分别适用于 2024 与 2026 年车型",
    )

    assert set(group.source_ids) == {source_a.id, source_b.id}


def test_conflict_group_requires_at_least_two_sources(db_session):
    fixture = seed_org_roles(db_session)
    source = add_valid_source(db_session, fixture.org.id)

    with pytest.raises(ValueError):
        mark_conflicting_sources(
            db_session,
            fixture.org.id,
            [source.id],
            fixture.reviewer.id,
            "只有一个来源无法构成冲突",
        )


@pytest.mark.parametrize(
    "url",
    [
        "https://",
        "http://",
        "https://   ",
        "http://   ",
        "ftp://example.invalid/source",
    ],
)
def test_malformed_url_blocks_publication(db_session, url):
    fixture = seed_org_roles(db_session)
    version = create_pending_version_with_source_url(db_session, fixture, url)

    with pytest.raises(SourceReadinessError):
        approve_and_publish(db_session, fixture.org.id, version.id, fixture.reviewer.id, "通过")


def test_editor_cannot_mark_conflict_group(db_session):
    fixture = seed_org_roles(db_session)
    source_a = add_valid_source(db_session, fixture.org.id)
    source_b = add_valid_source(db_session, fixture.org.id)

    with pytest.raises(PermissionDenied):
        mark_conflicting_sources(
            db_session,
            fixture.org.id,
            [source_a.id, source_b.id],
            fixture.editor.id,
            "编辑不能标记冲突",
        )


def test_teacher_cannot_mark_conflict_group(db_session):
    fixture = seed_org_roles(db_session)
    teacher = User(email="teacher-demo@example.invalid", password_hash="hash")
    db_session.add(teacher)
    db_session.flush()
    db_session.add(
        Membership(
            organization_id=fixture.org.id,
            user_id=teacher.id,
            role=MembershipRole.TEACHER.value,
        )
    )
    db_session.commit()
    source_a = add_valid_source(db_session, fixture.org.id)
    source_b = add_valid_source(db_session, fixture.org.id)

    with pytest.raises(PermissionDenied):
        mark_conflicting_sources(
            db_session,
            fixture.org.id,
            [source_a.id, source_b.id],
            teacher.id,
            "教师不能标记冲突",
        )


def test_other_org_reviewer_cannot_mark_org_a_sources(db_session):
    fixture_a = seed_org_roles(db_session, slug="org-a")
    fixture_b = seed_org_roles(db_session, slug="org-b")
    source_a = add_valid_source(db_session, fixture_a.org.id)
    source_b = add_valid_source(db_session, fixture_a.org.id)

    with pytest.raises(PermissionDenied):
        mark_conflicting_sources(
            db_session,
            fixture_a.org.id,
            [source_a.id, source_b.id],
            fixture_b.reviewer.id,
            "跨机构标记冲突",
        )


def test_blank_scope_note_is_rejected(db_session):
    fixture = seed_org_roles(db_session)
    source_a = add_valid_source(db_session, fixture.org.id)
    source_b = add_valid_source(db_session, fixture.org.id)

    with pytest.raises(ValueError):
        mark_conflicting_sources(
            db_session,
            fixture.org.id,
            [source_a.id, source_b.id],
            fixture.reviewer.id,
            "   ",
        )
