import pytest

from app.platform.bootstrap import bootstrap_from_environment
from app.platform.models import Membership, Organization, User
from app.platform.security import verify_password


def test_environment_bootstrap_creates_org_owner_and_editor(db_session):
    result = bootstrap_from_environment(
        db_session,
        {
            "BOOTSTRAP_OWNER_PASSWORD": "owner-password-123",
            "BOOTSTRAP_EDITOR_PASSWORD": "editor-password-456",
        },
    )

    organization = db_session.query(Organization).filter_by(slug="hunan-demo").one()
    memberships = {
        membership.user.email: membership.role
        for membership in db_session.query(Membership).filter_by(organization_id=organization.id)
    }
    owner = db_session.query(User).filter_by(email="owner@hunan-demo.local").one()
    editor = db_session.query(User).filter_by(email="editor@hunan-demo.local").one()

    assert result.created_organization is True
    assert result.created_accounts == 2
    assert memberships == {
        "owner@hunan-demo.local": "owner",
        "editor@hunan-demo.local": "editor",
    }
    assert verify_password("owner-password-123", owner.password_hash) is True
    assert verify_password("editor-password-456", editor.password_hash) is True


def test_environment_bootstrap_is_idempotent(db_session):
    environment = {
        "BOOTSTRAP_OWNER_PASSWORD": "owner-password-123",
        "BOOTSTRAP_EDITOR_PASSWORD": "editor-password-456",
    }

    bootstrap_from_environment(db_session, environment)
    second = bootstrap_from_environment(db_session, environment)

    assert second.created_organization is False
    assert second.created_accounts == 0
    assert db_session.query(Organization).count() == 1
    assert db_session.query(User).count() == 2
    assert db_session.query(Membership).count() == 2


def test_environment_bootstrap_requires_both_passwords_when_one_is_set(db_session):
    with pytest.raises(ValueError, match="必须同时提供"):
        bootstrap_from_environment(
            db_session,
            {"BOOTSTRAP_OWNER_PASSWORD": "owner-password-123"},
        )

    assert db_session.query(Organization).count() == 0
