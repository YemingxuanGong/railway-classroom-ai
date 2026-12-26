import pytest

from app.platform.content_service import (
    ResourceNotFound,
    get_source_for_org,
    get_version_for_org,
    withdraw_version,
)
from tests.platform.factories import (
    add_valid_source,
    seed_two_orgs_with_version,
)


def test_org_b_cannot_read_org_a_version(db_session):
    org_a, org_b, version = seed_two_orgs_with_version(db_session)

    with pytest.raises(ResourceNotFound):
        get_version_for_org(db_session, org_b.org.id, version.id)


def test_org_b_cannot_withdraw_org_a_version(db_session):
    org_a, org_b, version = seed_two_orgs_with_version(db_session)

    with pytest.raises(ResourceNotFound):
        withdraw_version(
            db_session,
            org_b.org.id,
            version.id,
            org_b.owner.id,
            "越权撤回",
        )


def test_org_b_cannot_read_org_a_source(db_session):
    org_a, org_b, _ = seed_two_orgs_with_version(db_session)
    source = add_valid_source(db_session, org_a.org.id)
    db_session.commit()

    with pytest.raises(ResourceNotFound):
        get_source_for_org(db_session, org_b.org.id, source.id)
