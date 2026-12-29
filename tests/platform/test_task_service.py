from datetime import datetime, timedelta, timezone

import pytest

from app.platform.content_service import (
    approve_and_publish,
    create_revision_from_published,
    submit_for_review,
    withdraw_version,
)
from app.platform.models import (
    AuditLog,
    ContentVersion,
    Membership,
    MembershipRole,
    User,
)
from app.platform.task_models import TaskOpenCounter
from app.platform.task_schemas import TaskItemInput, TaskSheetInput
from app.platform.task_service import (
    TaskNotFound,
    TaskPermissionDenied,
    TaskValidationError,
    create_task_sheet,
    get_public_task,
    increment_task_open,
    publish_task_sheet,
    revise_task_sheet,
    withdraw_task_sheet,
)
from tests.platform.factories import publish_valid_version, seed_org_roles


def task_payload(fixture, title="电力机车观察任务"):
    return TaskSheetInput(
        title=title,
        instructions="观察页面并记录能量转换过程。",
        age_range="初中",
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        items=[
            TaskItemInput(
                exhibit_id=fixture.exhibit.id,
                task_text="电力机车通过什么装置引入电能？",
                selected_questions=["讲解正文是什么？"],
            )
        ],
    )


def published_fixture(db_session, slug="task-demo"):
    fixture = seed_org_roles(db_session, slug=slug)
    publish_valid_version(db_session, fixture)
    return fixture


def test_teacher_creates_publishes_and_public_reads_fixed_snapshot(db_session):
    fixture = published_fixture(db_session)
    teacher = User(email="teacher@example.invalid", password_hash="hash")
    db_session.add(teacher)
    db_session.flush()
    db_session.add(Membership(organization_id=fixture.org.id, user_id=teacher.id, role=MembershipRole.TEACHER.value))
    db_session.commit()
    sheet = create_task_sheet(db_session, fixture.org.id, teacher.id, task_payload(fixture))
    with pytest.raises(TaskNotFound):
        get_public_task(db_session, sheet.activity_code)
    published = publish_task_sheet(db_session, fixture.org.id, teacher.id, sheet.id)
    view = get_public_task(db_session, sheet.activity_code)

    assert published.state == "published"
    assert view.version.id == published.id
    assert view.items[0].content_version_id == fixture.exhibit.published_version_id
    assert view.items[0].suggested_questions_json == ["讲解正文是什么？"]


def test_task_rejects_selected_question_not_in_published_version(db_session):
    fixture = published_fixture(db_session, slug="task-question-source")
    payload = task_payload(fixture)
    payload.items[0].selected_questions = ["未在当前发布版本中出现的问题"]

    with pytest.raises(TaskValidationError, match="已发布版本"):
        create_task_sheet(db_session, fixture.org.id, fixture.owner.id, payload)


def test_task_open_counter_is_anonymous_and_atomic(db_session):
    fixture = published_fixture(db_session, slug="task-open")
    sheet = create_task_sheet(db_session, fixture.org.id, fixture.owner.id, task_payload(fixture))
    publish_task_sheet(db_session, fixture.org.id, fixture.owner.id, sheet.id)
    view = get_public_task(db_session, sheet.activity_code)
    increment_task_open(db_session, view)
    increment_task_open(db_session, view)

    counter = db_session.query(TaskOpenCounter).one()
    assert counter.open_count == 2
    assert not hasattr(counter, "student_name")


def test_revision_publish_supersedes_and_withdraw_removes_public_access(db_session):
    fixture = published_fixture(db_session, slug="task-rev")
    sheet = create_task_sheet(db_session, fixture.org.id, fixture.owner.id, task_payload(fixture))
    first = publish_task_sheet(db_session, fixture.org.id, fixture.owner.id, sheet.id)
    revised = revise_task_sheet(db_session, fixture.org.id, fixture.owner.id, sheet.id, task_payload(fixture, "修订任务"))
    assert get_public_task(db_session, sheet.activity_code).version.id == first.id

    publish_task_sheet(db_session, fixture.org.id, fixture.owner.id, sheet.id, revised.id)
    assert get_public_task(db_session, sheet.activity_code).version.title == "修订任务"
    withdraw_task_sheet(db_session, fixture.org.id, fixture.owner.id, sheet.id)
    with pytest.raises(TaskNotFound):
        get_public_task(db_session, sheet.activity_code)


def test_task_rejects_editor_and_cross_org_or_unpublished_exhibit(db_session):
    fixture = published_fixture(db_session, slug="task-perm")
    with pytest.raises(TaskPermissionDenied):
        create_task_sheet(db_session, fixture.org.id, fixture.editor.id, task_payload(fixture))

    other = seed_org_roles(db_session, slug="task-other")
    with pytest.raises(TaskValidationError):
        create_task_sheet(db_session, fixture.org.id, fixture.owner.id, task_payload(other))


def test_expired_task_is_not_public(db_session):
    fixture = published_fixture(db_session, slug="task-expired")
    payload = task_payload(fixture)
    sheet = create_task_sheet(db_session, fixture.org.id, fixture.owner.id, payload)
    publish_task_sheet(db_session, fixture.org.id, fixture.owner.id, sheet.id)
    with pytest.raises(TaskNotFound):
        get_public_task(db_session, sheet.activity_code, now=datetime.now(timezone.utc) + timedelta(days=8))


def test_unpublished_revision_does_not_change_active_task_expiry(db_session):
    fixture = published_fixture(db_session, slug="task-expiry-isolation")
    sheet = create_task_sheet(db_session, fixture.org.id, fixture.owner.id, task_payload(fixture))
    published = publish_task_sheet(db_session, fixture.org.id, fixture.owner.id, sheet.id)

    expired_revision = task_payload(fixture, "已过期修订")
    expired_revision.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    revised = revise_task_sheet(
        db_session, fixture.org.id, fixture.owner.id, sheet.id, expired_revision
    )

    view = get_public_task(db_session, sheet.activity_code)
    assert view.version.id == published.id
    assert view.version.expires_at == published.expires_at
    with pytest.raises(TaskValidationError):
        publish_task_sheet(db_session, fixture.org.id, fixture.owner.id, sheet.id, revised.id)


def test_task_lifecycle_writes_actor_and_action_audit_logs(db_session):
    fixture = published_fixture(db_session, slug="task-audit")
    sheet = create_task_sheet(db_session, fixture.org.id, fixture.owner.id, task_payload(fixture))
    first = publish_task_sheet(db_session, fixture.org.id, fixture.owner.id, sheet.id)
    revised = revise_task_sheet(
        db_session, fixture.org.id, fixture.owner.id, sheet.id, task_payload(fixture, "新版本")
    )
    publish_task_sheet(db_session, fixture.org.id, fixture.owner.id, sheet.id, revised.id)
    withdraw_task_sheet(db_session, fixture.org.id, fixture.owner.id, sheet.id)

    logs = db_session.query(AuditLog).filter(
        AuditLog.organization_id == fixture.org.id,
        AuditLog.action.like("task_%"),
    ).all()
    actions = [log.action for log in logs]
    assert "task_sheet.create" in actions
    assert "task_version.revise" in actions
    assert "task_version.publish" in actions
    assert "task_version.withdraw" in actions
    assert all(log.actor_id == fixture.owner.id for log in logs)
    assert any(log.entity_id == first.id for log in logs)


def test_withdrawing_referenced_exhibit_invalidates_public_task(db_session):
    fixture = published_fixture(db_session, slug="task-withdrawn-exhibit")
    sheet = create_task_sheet(db_session, fixture.org.id, fixture.owner.id, task_payload(fixture))
    publish_task_sheet(db_session, fixture.org.id, fixture.owner.id, sheet.id)
    assert get_public_task(db_session, sheet.activity_code).sheet.id == sheet.id

    withdraw_version(
        db_session,
        fixture.org.id,
        fixture.exhibit.published_version_id,
        fixture.reviewer.id,
        "展项内容维护",
    )

    with pytest.raises(TaskNotFound):
        get_public_task(db_session, sheet.activity_code)


def test_new_exhibit_version_keeps_task_snapshot_until_exhibit_is_withdrawn(db_session):
    fixture = published_fixture(db_session, slug="task-snapshot-after-revision")
    first_version_id = fixture.exhibit.published_version_id
    sheet = create_task_sheet(db_session, fixture.org.id, fixture.owner.id, task_payload(fixture))
    publish_task_sheet(db_session, fixture.org.id, fixture.owner.id, sheet.id)

    draft = create_revision_from_published(
        db_session,
        fixture.org.id,
        first_version_id,
        fixture.editor.id,
    )
    submit_for_review(db_session, fixture.org.id, draft.id, fixture.editor.id)
    second_version = approve_and_publish(
        db_session,
        fixture.org.id,
        draft.id,
        fixture.reviewer.id,
        "新版内容审核通过",
    )

    view = get_public_task(db_session, sheet.activity_code)
    assert view.items[0].content_version_id == first_version_id
    assert db_session.get(ContentVersion, first_version_id).state == "superseded"

    withdraw_version(
        db_session,
        fixture.org.id,
        second_version.id,
        fixture.reviewer.id,
        "展项内容维护",
    )
    with pytest.raises(TaskNotFound):
        get_public_task(db_session, sheet.activity_code)
