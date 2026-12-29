from types import SimpleNamespace

from app.platform.content_service import approve_and_publish, submit_for_review
from app.platform.models import (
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


def seed_org_roles(db, slug="demo", password_hash="hash"):
    org = Organization(slug=slug, name=f"机构 {slug}")
    owner = User(email=f"owner-{slug}@example.invalid", password_hash=password_hash)
    editor = User(email=f"editor-{slug}@example.invalid", password_hash=password_hash)
    reviewer = User(email=f"reviewer-{slug}@example.invalid", password_hash=password_hash)
    db.add_all([org, owner, editor, reviewer])
    db.flush()
    db.add_all([
        Membership(organization_id=org.id, user_id=owner.id, role=MembershipRole.OWNER.value),
        Membership(organization_id=org.id, user_id=editor.id, role=MembershipRole.EDITOR.value),
        Membership(organization_id=org.id, user_id=reviewer.id, role=MembershipRole.REVIEWER.value),
    ])
    exhibition = Exhibition(organization_id=org.id, slug=f"exhibition-{slug}", title="测试展")
    db.add(exhibition)
    db.flush()
    zone = Zone(organization_id=org.id, exhibition_id=exhibition.id, slug=f"zone-{slug}", title="测试展区")
    db.add(zone)
    db.flush()
    exhibit = Exhibit(organization_id=org.id, zone_id=zone.id, slug=f"exhibit-{slug}", title="测试展项")
    db.add(exhibit)
    db.commit()
    return SimpleNamespace(
        org=org,
        owner=owner,
        editor=editor,
        reviewer=reviewer,
        exhibition=exhibition,
        zone=zone,
        exhibit=exhibit,
    )


def add_valid_source(db, organization_id):
    source = SourceRecord(
        organization_id=organization_id,
        title="公开科普资料",
        publisher="公开机构",
        url="https://example.invalid/source",
        published_on="2026-01-01",
        accessed_on="2026-12-26",
        rights_basis="项目自行概括公开资料，未收录原文",
        review_state="approved",
    )
    db.add(source)
    db.flush()
    return source


def create_draft_with_valid_source(db, fixture, created_by=None):
    body = {
        mode: {"title": "讲解", "body": f"{mode} 讲解正文", "suggested_questions": ["讲解正文是什么？"]}
        for mode in ("public", "student", "advanced", "teacher")
    }
    version = ContentVersion(
        organization_id=fixture.org.id,
        exhibit_id=fixture.exhibit.id,
        version_number=1,
        state="draft",
        body_json=body,
        contains_ai_draft=False,
        created_by=created_by or fixture.editor.id,
    )
    version.sources.append(add_valid_source(db, fixture.org.id))
    db.add(version)
    db.flush()
    fixture.exhibit.latest_version_id = version.id
    db.commit()
    return version


def publish_valid_version(db, fixture):
    version = create_draft_with_valid_source(db, fixture)
    submit_for_review(db, fixture.org.id, version.id, fixture.editor.id)
    return approve_and_publish(
        db,
        fixture.org.id,
        version.id,
        fixture.reviewer.id,
        "测试通过",
    )


def create_pending_version_with_source(db, fixture, rights_basis):
    body = {
        mode: {"title": "讲解", "body": f"{mode} 讲解正文", "suggested_questions": ["讲解正文是什么？"]}
        for mode in ("public", "student", "advanced", "teacher")
    }
    source = SourceRecord(
        organization_id=fixture.org.id,
        title="来源待核对",
        publisher="公开机构",
        url="https://example.invalid/source",
        published_on="2026-01-01",
        accessed_on="2026-12-26",
        rights_basis=rights_basis,
        review_state="approved",
    )
    version = ContentVersion(
        organization_id=fixture.org.id,
        exhibit_id=fixture.exhibit.id,
        version_number=1,
        state="draft",
        body_json=body,
        contains_ai_draft=False,
        created_by=fixture.editor.id,
    )
    version.sources.append(source)
    db.add(version)
    db.flush()
    fixture.exhibit.latest_version_id = version.id
    db.commit()
    return submit_for_review(db, fixture.org.id, version.id, fixture.editor.id)


def create_pending_version_with_source_url(db, fixture, url):
    body = {
        mode: {"title": "讲解", "body": f"{mode} 讲解正文", "suggested_questions": ["讲解正文是什么？"]}
        for mode in ("public", "student", "advanced", "teacher")
    }
    source = SourceRecord(
        organization_id=fixture.org.id,
        title="来源待核对",
        publisher="公开机构",
        url=url,
        published_on="2026-01-01",
        accessed_on="2026-12-26",
        rights_basis="项目自行概括公开资料，未收录原文",
        review_state="approved",
    )
    version = ContentVersion(
        organization_id=fixture.org.id,
        exhibit_id=fixture.exhibit.id,
        version_number=1,
        state="draft",
        body_json=body,
        contains_ai_draft=False,
        created_by=fixture.editor.id,
    )
    version.sources.append(source)
    db.add(version)
    db.flush()
    fixture.exhibit.latest_version_id = version.id
    db.commit()
    return submit_for_review(db, fixture.org.id, version.id, fixture.editor.id)


def seed_two_orgs_with_version(db):
    a = seed_org_roles(db, slug="org-a")
    b = seed_org_roles(db, slug="org-b")
    version = publish_valid_version(db, a)
    return a, b, version
