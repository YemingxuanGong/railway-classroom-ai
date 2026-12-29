from app.platform.content_service import approve_and_publish, submit_for_review
from app.platform.models import ConflictGroup, ContentVersion, Exhibit, SourceRecord
from app.platform.public_qa import VisitorQuestion, plan_evidence

from tests.platform.factories import add_valid_source, seed_org_roles


def _publish_body(db, fixture, body, slug="gauge", mode_bodies=None):
    exhibit = Exhibit(
        organization_id=fixture.org.id,
        zone_id=fixture.zone.id,
        slug=slug,
        title=f"展项 {slug}",
    )
    db.add(exhibit)
    db.flush()
    source = add_valid_source(db, fixture.org.id)
    modes = {
        mode: {
            "title": f"{slug} {mode}",
            "body": (mode_bodies or {}).get(mode, body),
            "suggested_questions": [],
        }
        for mode in ("public", "student", "advanced", "teacher")
    }
    version = ContentVersion(
        organization_id=fixture.org.id,
        exhibit_id=exhibit.id,
        version_number=1,
        state="draft",
        body_json=modes,
        contains_ai_draft=False,
        created_by=fixture.editor.id,
    )
    version.sources.append(source)
    db.add(version)
    db.flush()
    exhibit.latest_version_id = version.id
    db.commit()
    submit_for_review(db, fixture.org.id, version.id, fixture.editor.id)
    approve_and_publish(db, fixture.org.id, version.id, fixture.reviewer.id, "通过")
    return exhibit, version, source


def _question(slug, text):
    return VisitorQuestion(org_slug="demo", exhibit_slug=slug, mode="student", question=text)


def test_current_exhibit_evidence_wins(db_session):
    fixture = seed_org_roles(db_session)
    _publish_body(db_session, fixture, "我国标准轨距为1435毫米，保持轨距稳定对行车安全很重要。")

    plan = plan_evidence(db_session, _question("gauge", "什么是标准轨距？"))

    assert plan.scope == "exhibit"
    assert len(plan.evidence) == 1
    assert plan.evidence[0].passage.document_id


def test_other_published_exhibit_is_used_only_as_collection_fallback(db_session):
    fixture = seed_org_roles(db_session)
    _publish_body(db_session, fixture, "电力机车通过受电弓获取电能并转化为动能。", "locomotive")
    _publish_body(db_session, fixture, "在站台候车必须遵守安全线并等待列车停稳。", "safety")

    plan = plan_evidence(db_session, _question("locomotive", "站台候车要遵守什么安全线？"))

    assert plan.scope == "collection"
    assert plan.evidence
    assert "safety" in plan.evidence[0].passage.title


def test_same_exhibit_other_mode_wins_before_other_exhibit_fallback(db_session):
    fixture = seed_org_roles(db_session)
    current, _, _ = _publish_body(
        db_session,
        fixture,
        "机车把电能转换为牵引动力。",
        "locomotive",
        mode_bodies={
            "student": "受电弓安装在电力机车车顶，从接触网取得电流。",
        },
    )
    _publish_body(
        db_session,
        fixture,
        "受电弓安装在轨道车辆车顶并连接接触网。",
        "pantograph",
    )

    plan = plan_evidence(db_session, _question("locomotive", "受电弓装在哪里？"))

    assert plan.scope == "exhibit"
    assert plan.evidence
    assert plan.evidence[0].passage.document_id == current.id
    assert "student" in plan.evidence[0].passage.id


def test_draft_and_withdrawn_exhibits_never_enter_collection_fallback(db_session):
    fixture = seed_org_roles(db_session)
    _publish_body(db_session, fixture, "电力机车通过受电弓获得动能。", "locomotive")
    _publish_body(db_session, fixture, "已知已发布内容。", "published")
    exhibit = Exhibit(organization_id=fixture.org.id, zone_id=fixture.zone.id, slug="draft", title="草稿")
    db_session.add(exhibit)
    db_session.flush()
    version = ContentVersion(
        organization_id=fixture.org.id,
        exhibit_id=exhibit.id,
        version_number=1,
        state="draft",
        body_json={"public": {"title": "草稿", "body": "量子磁浮秘密实验线", "suggested_questions": []}},
        contains_ai_draft=False,
        created_by=fixture.editor.id,
    )
    db_session.add(version)
    db_session.commit()

    plan = plan_evidence(db_session, _question("locomotive", "量子磁浮秘密实验线是什么？"))

    assert plan.scope == "unavailable"
    assert plan.evidence == ()


def test_reviewer_conflict_group_stops_evidence_synthesis(db_session):
    fixture = seed_org_roles(db_session)
    exhibit, _, _ = _publish_body(db_session, fixture, "某个参数在不同年份资料中存在不同说明。")
    source_a = add_valid_source(db_session, fixture.org.id)
    source_b = add_valid_source(db_session, fixture.org.id)
    group = ConflictGroup(
        organization_id=fixture.org.id,
        reviewer_id=fixture.reviewer.id,
        scope_note="分别适用于不同年份",
        source_ids=[source_a.id, source_b.id],
    )
    db_session.add(group)
    db_session.flush()
    exhibit.conflict_group_id = group.id
    db_session.commit()

    plan = plan_evidence(db_session, _question(exhibit.slug, "这个参数是多少？"))

    assert plan.scope == "conflict"
    assert plan.conflict_group.id == group.id
    assert plan.evidence == ()



def test_collection_fallback_blocks_when_matched_exhibit_has_conflict(db_session):
    fixture = seed_org_roles(db_session)
    _publish_body(db_session, fixture, "电力机车通过受电弓获得电能并转化为动能。", "locomotive")
    conflicting_exhibit, _, _ = _publish_body(
        db_session,
        fixture,
        "站台候车必须遵守安全线并等待列车停稳。",
        "safety",
    )
    source_a = add_valid_source(db_session, fixture.org.id)
    source_b = add_valid_source(db_session, fixture.org.id)
    group = ConflictGroup(
        organization_id=fixture.org.id,
        reviewer_id=fixture.reviewer.id,
        scope_note="不同站台适用范围存在差异",
        source_ids=[source_a.id, source_b.id],
    )
    db_session.add(group)
    db_session.flush()
    conflicting_exhibit.conflict_group_id = group.id
    db_session.commit()

    plan = plan_evidence(db_session, _question("locomotive", "站台候车要遵守什么安全线？"))

    assert plan.scope == "conflict"
    assert plan.conflict_group.id == group.id
    assert plan.evidence == ()
