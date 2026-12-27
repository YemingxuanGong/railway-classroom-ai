from __future__ import annotations

from contextlib import nullcontext

import pytest

from app.platform.content_service import (
    approve_and_publish,
    attach_approved_sources,
    create_exhibit_draft,
    create_reviewed_source,
    submit_for_review,
)
from app.platform.models import (
    AuditLog,
    ContentVersion,
    Exhibit,
    Exhibition,
    Membership,
    MembershipRole,
    Organization,
    SourceRecord,
    User,
    Zone,
)
from app.platform.v1_content import load_v1_content
from app.platform.v1_cli import main as v1_cli_main
from app.platform.v1_seeding import (
    V1SeedError,
    inspect_v1_acceptance,
    seed_v1_content,
)


def _seed_roles(db, slug: str = "hunan-demo"):
    org = Organization(slug=slug, name="湖南铁路装备科普虚拟展")
    editor = User(email="editor-plan4@example.invalid", password_hash="hash")
    reviewer = User(email="reviewer-plan4@example.invalid", password_hash="hash")
    db.add_all([org, editor, reviewer])
    db.flush()
    db.add_all(
        [
            Membership(organization_id=org.id, user_id=editor.id, role=MembershipRole.EDITOR.value),
            Membership(organization_id=org.id, user_id=reviewer.id, role=MembershipRole.REVIEWER.value),
        ]
    )
    db.commit()
    return org, editor, reviewer


def test_seed_creates_four_zones_twelve_pending_drafts_and_sources(db_session) -> None:
    org, editor, reviewer = _seed_roles(db_session)
    package = load_v1_content()

    result = seed_v1_content(
        db_session,
        package,
        org_slug=org.slug,
        editor_email=editor.email,
        reviewer_email=reviewer.email,
    )

    assert result.created_sources == len(package.sources)
    assert result.created_zones == 4
    assert result.created_exhibits == 12
    assert result.submitted_versions == 12
    assert result.published_versions == 0
    assert db_session.query(Exhibition).filter_by(organization_id=org.id, title=package.title).count() == 1
    assert db_session.query(Zone).filter_by(organization_id=org.id).count() == 4
    assert db_session.query(Exhibit).filter_by(organization_id=org.id).count() == 12
    versions = db_session.query(ContentVersion).filter_by(organization_id=org.id).all()
    assert len(versions) == 12
    assert {version.state for version in versions} == {"pending_review"}
    assert all(version.contains_ai_draft for version in versions)
    assert all(len(version.sources) >= 1 for version in versions)
    assert db_session.query(AuditLog).filter_by(entity_type="content_version", action="edit_draft").count() == 12


def test_seed_is_idempotent_and_explicit_publish_makes_v1_ready(db_session) -> None:
    org, editor, reviewer = _seed_roles(db_session)
    package = load_v1_content()

    first = seed_v1_content(
        db_session,
        package,
        org_slug=org.slug,
        editor_email=editor.email,
        reviewer_email=reviewer.email,
    )
    pending = inspect_v1_acceptance(db_session, org.slug, package)
    assert pending.ready is False
    assert pending.published_exhibits == 0

    repeated = seed_v1_content(
        db_session,
        package,
        org_slug=org.slug,
        editor_email=editor.email,
        reviewer_email=reviewer.email,
    )
    assert repeated.created_exhibits == 0
    assert repeated.submitted_versions == 0
    assert len(repeated.skipped_existing) == 12

    published = seed_v1_content(
        db_session,
        package,
        org_slug=org.slug,
        editor_email=editor.email,
        reviewer_email=reviewer.email,
        publish=True,
        confirm_reviewed=True,
    )
    assert first.created_exhibits == 12
    assert published.published_versions == 12
    ready = inspect_v1_acceptance(db_session, org.slug, package)
    assert ready.ready is True
    assert ready.zone_count == 4
    assert ready.published_exhibits == 12
    assert ready.missing_exhibits == ()
    assert ready.incomplete_modes == ()
    assert ready.missing_sources == ()

    again = seed_v1_content(
        db_session,
        package,
        org_slug=org.slug,
        editor_email=editor.email,
        reviewer_email=reviewer.email,
        publish=True,
        confirm_reviewed=True,
    )
    assert again.created_exhibits == 0
    assert again.published_versions == 0
    assert db_session.query(ContentVersion).filter_by(organization_id=org.id).count() == 12


def test_publish_requires_confirmation_and_distinct_reviewer(db_session) -> None:
    org, editor, reviewer = _seed_roles(db_session)
    package = load_v1_content()

    with pytest.raises(V1SeedError, match="confirm_reviewed"):
        seed_v1_content(
            db_session,
            package,
            org_slug=org.slug,
            editor_email=editor.email,
            reviewer_email=reviewer.email,
            publish=True,
        )

    with pytest.raises(V1SeedError, match="不同"):
        seed_v1_content(
            db_session,
            package,
            org_slug=org.slug,
            editor_email=editor.email,
            reviewer_email=editor.email,
            publish=True,
            confirm_reviewed=True,
        )

    assert db_session.query(Exhibit).filter_by(organization_id=org.id).count() == 0


def test_existing_published_traction_basics_is_preserved(db_session) -> None:
    org, editor, reviewer = _seed_roles(db_session)
    package = load_v1_content()
    exhibition = Exhibition(organization_id=org.id, slug="existing", title=package.title)
    db_session.add(exhibition)
    db_session.flush()
    zone = Zone(organization_id=org.id, exhibition_id=exhibition.id, slug="old-zone", title="机车动力")
    db_session.add(zone)
    db_session.flush()
    legacy = create_exhibit_draft(
        db_session,
        org.id,
        zone.id,
        "traction-basics",
        "已有展项",
        editor.id,
    )
    legacy.body_json = {
        mode: {"title": "已有展项", "body": f"已有版本正文，保持历史内容不变。{mode}", "suggested_questions": ["已有问题一", "已有问题二"]}
        for mode in ("public", "student", "advanced", "teacher")
    }
    source = create_reviewed_source(
        db_session,
        org.id,
        reviewer.id,
        "已有来源",
        "公开机构",
        "https://example.com/existing-source",
        "2026-01-01",
        "2026-12-29",
        "用于核对公开事实，项目自行概括，不收录原文。",
    )
    attach_approved_sources(db_session, legacy, org.id, [source.id])
    db_session.commit()
    submit_for_review(db_session, org.id, legacy.id, editor.id)
    approve_and_publish(db_session, org.id, legacy.id, reviewer.id, "已有审核")

    result = seed_v1_content(
        db_session,
        package,
        org_slug=org.slug,
        editor_email=editor.email,
        reviewer_email=reviewer.email,
        publish=True,
        confirm_reviewed=True,
    )

    assert "traction-basics" in result.skipped_existing
    versions = db_session.query(ContentVersion).join(Exhibit, Exhibit.id == ContentVersion.exhibit_id).filter(
        Exhibit.slug == "traction-basics",
        Exhibit.organization_id == org.id,
    ).all()
    assert len(versions) == 1
    assert versions[0].body_json["public"]["title"] == "已有展项"
    assert result.created_exhibits == 11
    assert db_session.query(Zone).filter_by(organization_id=org.id, title="机车动力").count() == 1


def test_v1_cli_validates_seeds_and_reports_acceptance(db_session, capsys) -> None:
    org, editor, reviewer = _seed_roles(db_session)
    factory = lambda: nullcontext(db_session)

    assert v1_cli_main(["validate"], session_factory=factory) == 0
    assert "12 个展项" in capsys.readouterr().out

    assert v1_cli_main(
        [
            "seed",
            "--org",
            org.slug,
            "--editor-email",
            editor.email,
            "--reviewer-email",
            reviewer.email,
        ],
        session_factory=factory,
    ) == 0
    assert '"created_exhibits": 12' in capsys.readouterr().out
    assert v1_cli_main(["acceptance", "--org", org.slug], session_factory=factory) == 1
    assert '"ready": false' in capsys.readouterr().out

    assert v1_cli_main(
        [
            "seed",
            "--org",
            org.slug,
            "--editor-email",
            editor.email,
            "--reviewer-email",
            reviewer.email,
            "--publish",
            "--confirm-reviewed",
        ],
        session_factory=factory,
    ) == 0
    assert '"published_versions": 12' in capsys.readouterr().out
    assert v1_cli_main(["acceptance", "--org", org.slug], session_factory=factory) == 0
    assert '"ready": true' in capsys.readouterr().out
