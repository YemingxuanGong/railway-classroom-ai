"""公开访客 API 的请求与响应模型。"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints


PublicModeName = Literal["public", "student", "advanced", "teacher"]
PublicQuestion = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=2, max_length=300),
]


class PublicModeContent(BaseModel):
    title: str
    body: str
    suggested_questions: list[str] = Field(default_factory=list)


class PublicSource(BaseModel):
    id: str
    title: str
    publisher: str
    url: str


class PublicOrganization(BaseModel):
    slug: str
    name: str


class PublicExhibitInfo(BaseModel):
    slug: str
    title: str
    exhibition_title: str
    zone_title: str


class PublicExhibitResponse(BaseModel):
    organization: PublicOrganization
    exhibit: PublicExhibitInfo
    content_version: int
    modes: dict[PublicModeName, PublicModeContent]
    sources: list[PublicSource]


class PublicAskRequest(BaseModel):
    org_slug: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    exhibit_slug: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    mode: PublicModeName
    question: PublicQuestion


class PublicEvidence(BaseModel):
    evidence_id: str
    id: str
    document_id: str
    title: str
    category: str
    text: str
    sources: list[PublicSource] = Field(default_factory=list)


class PublicAskResponse(BaseModel):
    status: str
    scope: str
    answer: str | None
    answer_id: str | None
    citation_ids: list[str]
    message: str
    evidence: list[PublicEvidence]
    conflict_sources: list[PublicSource]


class PublicFeedbackRequest(BaseModel):
    answer_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=36)]
    feedback_type: Literal["helpful", "content_error", "unresolved"]
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""


class PublicFeedbackResponse(BaseModel):
    status: Literal["created"] = "created"

