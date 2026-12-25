"""解析浏览器上传的纯文本资料，并把个人片段转换为可检索格式。"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from uuid import uuid4

from app.corpus import Passage, Source
from app.schemas import (
    ParsedDocument,
    ParsedUserPassage,
    ParseDocumentRequest,
    UserPassageInput,
)


ALLOWED_EXTENSIONS = frozenset({".txt", ".md"})
MAX_TEXT_CHARACTERS = 100_000
TARGET_CHUNK_CHARACTERS = 800
CHUNK_OVERLAP_CHARACTERS = 80


class UnsupportedDocumentType(ValueError):
    """上传文件不是允许的 TXT 或 Markdown 文件。"""


class DocumentTooLarge(ValueError):
    """上传文本超过服务器允许的字符数。"""


def _split_plain_text(text: str) -> list[str]:
    """优先在句末切分，生成带少量重叠且长度受控的片段。"""

    normalized = re.sub(r"[ \t]+", " ", text.strip())
    if len(normalized) <= TARGET_CHUNK_CHARACTERS:
        return [normalized]

    chunks: list[str] = []
    start = 0
    boundary_characters = "。！？；\n"
    while start < len(normalized):
        hard_end = min(start + TARGET_CHUNK_CHARACTERS, len(normalized))
        end = hard_end
        if hard_end < len(normalized):
            minimum_boundary = start + TARGET_CHUNK_CHARACTERS // 2
            boundary_positions = [
                normalized.rfind(character, minimum_boundary, hard_end)
                for character in boundary_characters
            ]
            best_boundary = max(boundary_positions)
            if best_boundary >= minimum_boundary:
                end = best_boundary + 1

        chunk = normalized[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(normalized):
            break
        start = max(end - CHUNK_OVERLAP_CHARACTERS, start + 1)
    return chunks


def _split_markdown_sections(text: str) -> list[tuple[str, str]]:
    """按二级标题分段；没有二级标题时按普通文本处理。"""

    sections: list[tuple[str, str]] = []
    current_title: str | None = None
    current_lines: list[str] = []

    def append_current() -> None:
        if current_title is None:
            return
        body = "\n".join(current_lines).strip()
        if body:
            sections.append((current_title, body))

    for line in text.splitlines():
        if line.startswith("## "):
            append_current()
            current_title = line.removeprefix("## ").strip() or "资料片段"
            current_lines = []
        elif current_title is not None:
            current_lines.append(line)
    append_current()
    return sections


def parse_user_document(request: ParseDocumentRequest) -> ParsedDocument:
    """检查文件类型与大小，返回由浏览器自行保存的分段结果。"""

    suffix = PurePosixPath(request.filename.replace("\\", "/")).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise UnsupportedDocumentType("只支持 TXT 和 Markdown（.md）文件")
    if len(request.text) > MAX_TEXT_CHARACTERS:
        raise DocumentTooLarge("单份资料不能超过 100000 个字符")

    document_id = uuid4().hex
    parsed_passages: list[ParsedUserPassage] = []
    markdown_sections = _split_markdown_sections(request.text) if suffix == ".md" else []

    source_sections = markdown_sections or [("资料正文", request.text)]
    for section_title, section_text in source_sections:
        chunks = _split_plain_text(section_text)
        for chunk_index, chunk in enumerate(chunks, start=1):
            title = section_title
            if len(chunks) > 1:
                title = f"{section_title}（第 {chunk_index} 段）"
            parsed_passages.append(
                ParsedUserPassage(
                    id=f"user:{document_id}:{len(parsed_passages) + 1:02d}",
                    document_id=document_id,
                    document_title=request.title,
                    title=title,
                    text=chunk,
                    source_label=request.source_label,
                )
            )

    return ParsedDocument(
        document_id=document_id,
        title=request.title,
        filename=request.filename,
        source_label=request.source_label,
        character_count=len(request.text),
        passages=parsed_passages,
    )


def user_inputs_to_passages(
    inputs: list[UserPassageInput],
) -> tuple[tuple[Passage, ...], dict[str, Source]]:
    """把浏览器回传的片段转换为与内置资料相同的检索对象。"""

    passages: list[Passage] = []
    sources: dict[str, Source] = {}
    for item in inputs:
        source_id = f"user-source:{item.document_id}"
        source_title = item.source_label or f"{item.document_title}（未填写出处）"
        sources.setdefault(
            source_id,
            Source(
                id=source_id,
                title=source_title,
                publisher="用户上传资料（来源未核实）",
                url="",
            ),
        )
        passage_id = item.id if item.id.startswith("user:") else f"user:{item.id}"
        passages.append(
            Passage(
                id=passage_id,
                document_id=item.document_id,
                document_title=item.document_title,
                title=item.title,
                category="个人资料",
                text=item.text,
                source_ids=(source_id,),
            )
        )
    return tuple(passages), sources
