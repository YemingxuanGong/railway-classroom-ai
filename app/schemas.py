"""第二阶段检索接口的数据结构。"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator


QuestionText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=2, max_length=200),
]


class RetrieveRequest(BaseModel):
    """用户提交的检索问题，不包含模型配置。"""

    question: QuestionText
    top_k: Annotated[int, Field(ge=1, le=5)] = 3
    user_passages: Annotated[list["UserPassageInput"], Field(max_length=100)] = Field(
        default_factory=list
    )

    @field_validator("user_passages")
    @classmethod
    def validate_user_passages(cls, passages: list["UserPassageInput"]) -> list["UserPassageInput"]:
        """限制浏览器回传的数据量，并阻止重复片段编号。"""

        ids = [
            passage.id if passage.id.startswith("user:") else f"user:{passage.id}"
            for passage in passages
        ]
        if len(ids) != len(set(ids)):
            raise ValueError("用户资料片段编号不能重复")
        if sum(len(passage.text) for passage in passages) > 180_000:
            raise ValueError("用户资料片段总长度超过限制")
        return passages


class UserPassageInput(BaseModel):
    """浏览器保存并随问题提交的个人资料片段。"""

    id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    document_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    document_title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ]
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1_500)]
    source_label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


class ParseDocumentRequest(BaseModel):
    """上传文件的文本内容；文件由浏览器读取，不写入服务器磁盘。"""

    filename: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    source_label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500_000)]


class ParsedUserPassage(BaseModel):
    """解析后返回给浏览器 IndexedDB 保存的资料片段。"""

    id: str
    document_id: str
    document_title: str
    title: str
    text: str
    source_label: str


class ParsedDocument(BaseModel):
    """一次本地资料解析的结果，服务器不保存此对象。"""

    document_id: str
    title: str
    filename: str
    source_label: str
    category: Literal["个人资料"] = "个人资料"
    character_count: int
    passages: list[ParsedUserPassage]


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


class QAEvidenceResult(PassageResult):
    """问答响应中带 E1、E2 编号的证据片段。"""

    evidence_id: str


class QAResponse(BaseModel):
    """经过证据和引用校验的问答结果。"""

    question: str
    status: Literal["answered", "insufficient_evidence", "unverified"]
    answer: str | None
    citation_ids: list[str]
    message: str
    evidence: list[QAEvidenceResult]
