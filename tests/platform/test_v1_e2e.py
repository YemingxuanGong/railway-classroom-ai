from __future__ import annotations

from app.platform.models import (
    ContentVersion,
    Membership,
    MembershipRole,
    Organization,
    SourceRecord,
    User,
)
from app.platform.public_service import get_published_exhibit
from app.platform.v1_content import PUBLIC_MODES, load_v1_content
from app.platform.v1_seeding import inspect_v1_acceptance, seed_v1_content


def _seed_roles(db):
    organization = Organization(slug="hunan-demo", name="湖南铁路装备科普虚拟展")
    editor = User(email="editor@hunan-demo.local", password_hash="hash")
    reviewer = User(email="reviewer@hunan-demo.local", password_hash="hash")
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
                role=MembershipRole.REVIEWER.value,
            ),
        ]
    )
    db.commit()
    return organization, editor, reviewer


def test_plan4_full_content_import_publish_and_public_read(db_session) -> None:
    organization, editor, reviewer = _seed_roles(db_session)
    package = load_v1_content()

    result = seed_v1_content(
        db_session,
        package,
        org_slug=organization.slug,
        editor_email=editor.email,
        reviewer_email=reviewer.email,
        publish=True,
        confirm_reviewed=True,
    )

    assert result.created_zones == 4
    assert result.created_exhibits == 12
    assert result.published_versions == 12
    report = inspect_v1_acceptance(db_session, organization.slug, package)
    assert report.ready is True
    assert report.published_exhibits == 12

    for expected in package.exhibits:
        view = get_published_exhibit(db_session, organization.slug, expected.slug)
        assert view.zone.title in {zone.title for zone in package.zones}
        assert view.version.reviewed_by == reviewer.id
        assert view.version.submitted_by == editor.id
        assert view.version.reviewed_by != view.version.submitted_by
        assert set(view.modes) == set(PUBLIC_MODES)
        assert view.sources
        for mode_name in PUBLIC_MODES:
            mode = view.modes[mode_name]
            assert len(mode["body"]) >= 40
            assert len(mode["suggested_questions"]) >= 2


def test_plan4_repeat_import_does_not_duplicate_sources_versions_or_audit(db_session) -> None:
    organization, editor, reviewer = _seed_roles(db_session)
    package = load_v1_content()

    seed_v1_content(
        db_session,
        package,
        org_slug=organization.slug,
        editor_email=editor.email,
        reviewer_email=reviewer.email,
        publish=True,
        confirm_reviewed=True,
    )
    version_count = db_session.query(ContentVersion).filter_by(organization_id=organization.id).count()
    source_count = db_session.query(SourceRecord).filter_by(organization_id=organization.id).count()

    repeated = seed_v1_content(
        db_session,
        package,
        org_slug=organization.slug,
        editor_email=editor.email,
        reviewer_email=reviewer.email,
        publish=True,
        confirm_reviewed=True,
    )

    assert repeated.created_exhibits == 0
    assert repeated.published_versions == 0
    assert len(repeated.skipped_existing) == 12
    assert db_session.query(ContentVersion).filter_by(organization_id=organization.id).count() == version_count
    assert db_session.query(SourceRecord).filter_by(organization_id=organization.id).count() == source_count
