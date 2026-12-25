"""第二阶段检索接口的数据结构。"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints


QuestionText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=2, max_length=200),
]


class RetrieveRequest(BaseModel):
    """用户提交的检索问题，不包含模型配置。"""

    question: QuestionText
    top_k: Annotated[int, Field(ge=1, le=5)] = 3


class SourceReference(BaseModel):
    """检索片段关联的公开来源。"""

    id: str
    title: str
    publisher: str
    url: str


class PassageResult(BaseModel):
    """一个与问题相关的原文片段。"""

    id: str
    document_id: str
    document_title: str
    title: str
    category: str
    text: str
    score: float
    matched_terms: list[str]
    sources: list[SourceReference]


class RetrieveResponse(BaseModel):
    """检索结果；当前阶段不包含生成的回答。"""

    question: str
    status: Literal["matched", "insufficient_evidence"]
    message: str
    results: list[PassageResult]
