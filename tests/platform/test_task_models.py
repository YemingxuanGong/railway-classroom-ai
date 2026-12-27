from datetime import datetime, timezone

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.platform.task_models import (
    TaskOpenCounter,
    TaskSheet,
    TaskSheetImmutableError,
    TaskSheetItem,
    TaskSheetVersion,
)
from tests.platform.factories import publish_valid_version, seed_org_roles


def _build_task(db_session, fixture):
    published = publish_valid_version(db_session, fixture)
    db_session.refresh(fixture.exhibit)
    sheet = TaskSheet(
        organization_id=fixture.org.id,
        created_by=fixture.owner.id,
        activity_code="activity-code-1",
        state="draft",
    )
    db_session.add(sheet)
    db_session.flush()
    version = TaskSheetVersion(
        organization_id=fixture.org.id,
        task_sheet_id=sheet.id,
        version_number=1,
        state="draft",
        title="机车动力观察任务",
        instructions="观察三种机车的动力来源。",
        age_range="小学高年级至初中",
        created_by=fixture.owner.id,
    )
    db_session.add(version)
    db_session.flush()
    item = TaskSheetItem(
        organization_id=fixture.org.id,
        task_version_id=version.id,
        exhibit_id=fixture.exhibit.id,
        content_version_id=published.id,
        sort_order=1,
        title_snapshot="机车怎样获得动力？",
        task_text="画一画燃料或电能转化为牵引动力的过程。",
        suggested_questions_json=["蒸汽机车靠什么产生动力？"],
        source_snapshot_json=[{"title": "速度之变", "publisher": "中国国家铁路集团有限公司网站"}],
    )
    db_session.add(item)
    db_session.commit()
    return sheet, version, item, published


def test_task_sheet_version_items_and_open_counter_round_trip(db_session):
    fixture = seed_org_roles(db_session, slug="task-roundtrip")
    sheet, version, item, published = _build_task(db_session, fixture)

    sheet.active_version_id = version.id
    sheet.state = "active"
    db_session.add(
        TaskOpenCounter(
            organization_id=fixture.org.id,
            usage_date="2026-12-28",
            task_sheet_id=sheet.id,
            task_version_id=version.id,
            open_count=1,
        )
    )
    db_session.commit()

    assert db_session.get(TaskSheet, sheet.id).active_version_id == version.id
    assert item.content_version_id == published.id
    assert item.title_snapshot == "机车怎样获得动力？"
    assert db_session.query(TaskOpenCounter).one().open_count == 1


def test_task_item_rejects_cross_exhibit_content_version_in_same_org(db_session):
    fixture = seed_org_roles(db_session, slug="task-integrity")
    _sheet, version, _item, published = _build_task(db_session, fixture)
    other = seed_org_roles(db_session, slug="task-other-exhibit")
    other_published = publish_valid_version(db_session, other)

    db_session.add(
        TaskSheetItem(
            organization_id=fixture.org.id,
            task_version_id=version.id,
            exhibit_id=other.exhibit.id,
            content_version_id=other_published.id,
            sort_order=2,
            title_snapshot="错误组合",
            task_text="不应写入",
            suggested_questions_json=[],
            source_snapshot_json=[],
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_activity_codes_and_daily_task_open_rows_are_unique(db_session):
    fixture = seed_org_roles(db_session, slug="task-unique")
    sheet, version, _item, _published = _build_task(db_session, fixture)
    db_session.add(
        TaskSheet(
            organization_id=fixture.org.id,
            created_by=fixture.owner.id,
            activity_code=sheet.activity_code,
            state="draft",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    first = TaskOpenCounter(
        organization_id=fixture.org.id,
        usage_date="2026-12-28",
        task_sheet_id=sheet.id,
        task_version_id=version.id,
        open_count=1,
    )
    db_session.add(first)
    db_session.commit()
    db_session.add(
        TaskOpenCounter(
            organization_id=fixture.org.id,
            usage_date="2026-12-28",
            task_sheet_id=sheet.id,
            task_version_id=version.id,
            open_count=1,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_task_snapshot_tables_have_no_student_answer_or_identity_fields(db_session):
    for model in (TaskSheet, TaskSheetVersion, TaskSheetItem, TaskOpenCounter):
        column_names = {column.name for column in inspect(model).columns}
        assert not any(
            token in column_name
            for column_name in column_names
            for token in ("student", "answer", "grade", "email", "ip_address")
        )


def test_published_task_version_and_items_are_immutable(db_session):
    fixture = seed_org_roles(db_session, slug="task-immutable")
    sheet, version, item, _published = _build_task(db_session, fixture)
    version.state = "published"
    version.published_at = datetime.now(timezone.utc)
    sheet.active_version_id = version.id
    sheet.state = "active"
    db_session.commit()

    version.title = "被篡改"
    with pytest.raises(Exception, match="不可修改"):
        db_session.commit()
    db_session.rollback()

    item.task_text = "被篡改"
    with pytest.raises(Exception, match="不可修改"):
        db_session.commit()


@pytest.mark.parametrize("protected_state", ["superseded", "withdrawn"])
def test_superseded_and_withdrawn_task_versions_remain_immutable(
    db_session, protected_state
):
    fixture = seed_org_roles(db_session, slug=f"task-immutable-{protected_state}")
    sheet, version, _item, _published = _build_task(db_session, fixture)
    version.state = "published"
    version.published_at = datetime.now(timezone.utc)
    sheet.active_version_id = version.id
    sheet.state = "active"
    db_session.commit()

    version.state = protected_state
    sheet.active_version_id = None
    db_session.commit()

    version.title = "被篡改的历史版本"
    with pytest.raises(TaskSheetImmutableError, match="不可修改"):
        db_session.commit()
    db_session.rollback()


def test_cannot_add_item_after_task_version_is_published(db_session):
    fixture = seed_org_roles(db_session, slug="task-no-late-items")
    sheet, version, _item, published = _build_task(db_session, fixture)
    version.state = "published"
    version.published_at = datetime.now(timezone.utc)
    sheet.active_version_id = version.id
    sheet.state = "active"
    db_session.commit()

    db_session.add(
        TaskSheetItem(
            organization_id=fixture.org.id,
            task_version_id=version.id,
            exhibit_id=fixture.exhibit.id,
            content_version_id=published.id,
            sort_order=2,
            title_snapshot="后补题目",
            task_text="不应写入",
            suggested_questions_json=[],
            source_snapshot_json=[],
        )
    )
    with pytest.raises(TaskSheetImmutableError):
        db_session.commit()
    db_session.rollback()


def test_active_version_must_belong_to_same_sheet_and_organization(db_session):
    fixture = seed_org_roles(db_session, slug="task-active-owner")
    sheet, version, _item, _published = _build_task(db_session, fixture)
    other_sheet = TaskSheet(
        organization_id=fixture.org.id,
        created_by=fixture.owner.id,
        activity_code="other-task-sheet",
        state="draft",
    )
    db_session.add(other_sheet)
    db_session.flush()
    other_version = TaskSheetVersion(
        organization_id=fixture.org.id,
        task_sheet_id=other_sheet.id,
        version_number=1,
        state="draft",
        title="另一个任务",
        instructions="",
        age_range="全年龄",
        created_by=fixture.owner.id,
    )
    db_session.add(other_version)
    db_session.commit()

    sheet.active_version_id = other_version.id
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
