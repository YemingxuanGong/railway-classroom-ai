import pytest

from app.platform.content_service import submit_for_review
from app.platform.models import ImmutableSourceError
from tests.platform.factories import (
    add_valid_source,
    create_draft_with_valid_source,
    publish_valid_version,
    seed_org_roles,
)


def test_draft_can_add_a_reviewed_source(db_session):
    fixture = seed_org_roles(db_session, slug="draft-sources")
    version = create_draft_with_valid_source(db_session, fixture)
    source = add_valid_source(db_session, fixture.org.id)

    version.sources.append(source)
    db_session.commit()

    assert source in version.sources


def test_pending_version_cannot_add_or_remove_sources(db_session):
    fixture = seed_org_roles(db_session, slug="pending-sources")
    version = create_draft_with_valid_source(db_session, fixture)
    existing = version.sources[0]
    extra = add_valid_source(db_session, fixture.org.id)
    submit_for_review(db_session, fixture.org.id, version.id, fixture.editor.id)

    with pytest.raises(ImmutableSourceError):
        version.sources.append(extra)
    with pytest.raises(ImmutableSourceError):
        version.sources.remove(existing)


def test_published_version_cannot_add_remove_or_replace_sources(db_session):
    fixture = seed_org_roles(db_session, slug="published-sources")
    version = publish_valid_version(db_session, fixture)
    existing = version.sources[0]
    extra = add_valid_source(db_session, fixture.org.id)

    with pytest.raises(ImmutableSourceError):
        version.sources.append(extra)
    with pytest.raises(ImmutableSourceError):
        version.sources.remove(existing)
    with pytest.raises(ImmutableSourceError):
        version.sources = [extra]
