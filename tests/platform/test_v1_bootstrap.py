from __future__ import annotations

import pytest

from app.platform.models import Membership, MembershipRole, Organization, User
from app.platform.v1_seeding import V1SeedError, seed_v1_from_environment


def _seed_accounts(db):
    organization = Organization(slug="hunan-demo", name="湖南铁路装备科普虚拟展")
    editor = User(email="editor@hunan-demo.local", password_hash="hash")
    reviewer = User(email="owner@hunan-demo.local", password_hash="hash")
    db.add_all([organization, editor, reviewer])
    db.flush()
    db.add_all(
        [
            Membership(
                organization_id=organization.id,
                user_id=editor.id,
                role=MembershipRole.EDITOR.value,
            ),
            Membership(
                organization_id=organization.id,
                user_id=reviewer.id,
                role=MembershipRole.OWNER.value,
            ),
        ]
    )
    db.commit()


def test_startup_seed_is_noop_without_explicit_flag(db_session) -> None:
    _seed_accounts(db_session)

    result = seed_v1_from_environment(db_session, {})

    assert result is None
    assert db_session.query(Organization).count() == 1


def test_startup_seed_imports_pending_drafts_and_is_idempotent(db_session) -> None:
    _seed_accounts(db_session)
    environment = {
        "SEED_V1_CONTENT": "true",
        "SEED_V1_ORG": "hunan-demo",
        "SEED_V1_EDITOR_EMAIL": "editor@hunan-demo.local",
        "SEED_V1_REVIEWER_EMAIL": "owner@hunan-demo.local",
    }

    result = seed_v1_from_environment(db_session, environment)

    assert result is not None
    assert result.created_exhibits == 12
    assert result.submitted_versions == 12
    assert result.published_versions == 0
    repeated = seed_v1_from_environment(db_session, environment)
    assert repeated is not None
    assert repeated.created_exhibits == 0
    assert repeated.submitted_versions == 0
    assert len(repeated.skipped_existing) == 12


def test_startup_publish_requires_both_publish_and_reviewed_flags(db_session) -> None:
    _seed_accounts(db_session)

    with pytest.raises(V1SeedError, match="confirm_reviewed"):
        seed_v1_from_environment(
            db_session,
            {
                "SEED_V1_CONTENT": "true",
                "SEED_V1_PUBLISH": "true",
            },
        )


def test_startup_can_publish_previously_submitted_seed_drafts(db_session) -> None:
    _seed_accounts(db_session)
    seed_v1_from_environment(db_session, {"SEED_V1_CONTENT": "true"})

    result = seed_v1_from_environment(
        db_session,
        {
            "SEED_V1_CONTENT": "true",
            "SEED_V1_PUBLISH": "true",
            "SEED_V1_CONFIRM_REVIEWED": "true",
        },
    )

    assert result is not None
    assert result.published_versions == 12
    assert result.created_exhibits == 0
