"""读取内置铁路资料、来源清单和分段元数据。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Mapping


PROJECT_ROOT = Path(__file__).resolve().parent.parent
CORPUS_DIR = PROJECT_ROOT / "data" / "corpus"
MANIFEST_PATH = CORPUS_DIR / "manifest.json"
SOURCES_PATH = PROJECT_ROOT / "data" / "sources.json"
RECRUITMENT_PATH = PROJECT_ROOT / "data" / "recruitment" / "records.json"


@dataclass(frozen=True, slots=True)
class Source:
    """回答或检索片段可以引用的公开来源。"""

    id: str
    title: str
    publisher: str
    url: str


@dataclass(frozen=True, slots=True)
class Passage:
    """由一个 Markdown 二级标题及其正文形成的检索单元。"""

    id: str
    document_id: str
    document_title: str
    title: str
    category: str
    text: str
    source_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Corpus:
    """检索所需的内置资料与来源映射。"""

    passages: tuple[Passage, ...]
    sources: Mapping[str, Source]


def _parse_sections(
    markdown: str,
    document_id: str,
    document_title: str,
    category: str,
    source_ids: tuple[str, ...],
) -> list[Passage]:
    """把每个二级标题下的内容拆成独立片段。"""

    passages: list[Passage] = []
    section_title: str | None = None
    section_lines: list[str] = []

    def append_current_section() -> None:
        if section_title is None:
            return
        text = "\n".join(section_lines).strip()
        if not text:
            raise ValueError(f"资料 {document_id} 的章节“{section_title}”没有正文")
        passages.append(
            Passage(
                id=f"{document_id}-{len(passages) + 1:02d}",
                document_id=document_id,
                document_title=document_title,
                title=section_title,
                category=category,
                text=text,
                source_ids=source_ids,
            )
        )

    for line in markdown.splitlines():
        if line.startswith("## "):
            append_current_section()
            section_title = line.removeprefix("## ").strip()
            section_lines = []
        elif section_title is not None:
            section_lines.append(line)

    append_current_section()
    if not passages:
        raise ValueError(f"资料 {document_id} 缺少二级标题")
    return passages


def load_corpus(
    corpus_dir: Path = CORPUS_DIR,
    manifest_path: Path = MANIFEST_PATH,
    sources_path: Path = SOURCES_PATH,
    recruitment_path: Path = RECRUITMENT_PATH,
) -> Corpus:
    """加载资料清单、Markdown 正文和来源元数据。

    加载时验证来源编号，避免检索结果引用到不存在的来源。
    """

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    source_records = json.loads(sources_path.read_text(encoding="utf-8"))["sources"]
    sources = {
        record["id"]: Source(
            id=record["id"],
            title=record["title"],
            publisher=record["publisher"],
            url=record["url"],
        )
        for record in source_records
    }

    passages: list[Passage] = []
    seen_documents: set[str] = set()
    for document in manifest["documents"]:
        document_id = document["id"]
        if document_id in seen_documents:
            raise ValueError(f"资料编号重复：{document_id}")
        seen_documents.add(document_id)

        source_ids = tuple(document["source_ids"])
        missing_sources = [source_id for source_id in source_ids if source_id not in sources]
        if not source_ids or missing_sources:
            raise ValueError(f"资料 {document_id} 引用了不存在的来源：{missing_sources}")

        markdown = (corpus_dir / document["path"]).read_text(encoding="utf-8")
        passages.extend(
            _parse_sections(
                markdown=markdown,
                document_id=document_id,
                document_title=document["title"],
                category=document["category"],
                source_ids=source_ids,
            )
        )

    # 招聘公告使用独立的结构化文件，方便按年度持续追加而不改动科普文档。
    from app.recruitment import load_recruitment

    recruitment_passages, recruitment_sources = load_recruitment(recruitment_path)
    passages.extend(recruitment_passages)
    sources.update(recruitment_sources)

    if not passages:
        raise ValueError("知识库中没有可检索的资料")
    return Corpus(passages=tuple(passages), sources=MappingProxyType(sources))
