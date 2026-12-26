import pytest

from app.platform.content_service import (
    SourceReadinessError,
    approve_and_publish,
    mark_conflicting_sources,
)
from tests.platform.factories import (
    add_valid_source,
    create_pending_version_with_source,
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
