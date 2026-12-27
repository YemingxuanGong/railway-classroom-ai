"""教师研学任务单的请求与响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints


ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
SelectedQuestion = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


class TaskItemInput(BaseModel):
    exhibit_id: Annotated[str, StringConstraints(min_length=1, max_length=36)]
    task_text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]
    selected_questions: Annotated[list[SelectedQuestion], Field(max_length=10)] = Field(
        default_factory=list
    )


class TaskSheetInput(BaseModel):
    title: ShortText
    instructions: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    age_range: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] = "全年龄"
    expires_at: datetime | None = None
    items: Annotated[list[TaskItemInput], Field(min_length=1, max_length=20)]


class TaskSourceOut(BaseModel):
    id: str
    title: str
    publisher: str
    url: str


class TaskItemOut(BaseModel):
    exhibit_id: str
    content_version_id: str
    title: str
    task_text: str
    suggested_questions: list[str]
    sources: list[TaskSourceOut]


class TaskSheetVersionOut(BaseModel):
    id: str
    version_number: int
    state: str
    title: str
    instructions: str
    age_range: str
    expires_at: str | None
    published_at: str | None
    items: list[TaskItemOut]


class StaffTaskSheetOut(BaseModel):
    id: str
    activity_code: str
    state: str
    active_version_id: str | None
    expires_at: str | None
    versions: list[TaskSheetVersionOut]


class PublishedTaskExhibitOut(BaseModel):
    id: str
    slug: str
    title: str
    content_version_id: str
    suggested_questions: list[str]


class PublicTaskOut(BaseModel):
    activity_code: str
    organization_name: str
    title: str
    instructions: str
    age_range: str
    expires_at: str | None
    version_number: int
    items: list[TaskItemOut]
    notice: str = "本任务单仅提供文字浏览，不收集学生答案、个人身份或成绩。"
