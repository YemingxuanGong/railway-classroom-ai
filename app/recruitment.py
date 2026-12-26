"""把公开铁路局招聘公告摘要加载为可检索片段和来源。"""

from __future__ import annotations

import json
from pathlib import Path

from app.corpus import Passage, Source


def load_recruitment(path: Path) -> tuple[tuple[Passage, ...], dict[str, Source]]:
    """读取按年份、铁路局和学历层次整理的专业索引。

    这里只保存官方公告中已经公开的专业信息，不推测未列出的专业，也不保存
    当前是否仍可报名等实时状态。
    """

    payload = json.loads(path.read_text(encoding="utf-8"))
    passages: list[Passage] = []
    sources: dict[str, Source] = {}
    seen_ids: set[str] = set()

    for record in payload["records"]:
        record_id = record["id"]
        if record_id in seen_ids:
            raise ValueError(f"招聘资料编号重复：{record_id}")
        seen_ids.add(record_id)

        source_id = f"recruitment:{record_id}"
        passage_id = f"recruitment:{record_id}"
        title = f"{record['year']}年 {record['bureau']} {record['degree']}招聘专业"
        keywords = "、".join(record["major_keywords"])
        text = (
            f"{record['year']}年，{record['bureau']}发布《{record['announcement']}》，"
            f"面向{record['degree']}毕业生。公告岗位表涉及的专业方向包括："
            f"{record['major_summary']} 可检索的专业关键词包括：{keywords}。"
            "本资料只是年度公告的专业索引；具体岗位、人数、工作地点、毕业年份、"
            "身体条件、专业名称和报名要求，以单位和官方原公告岗位表为准。"
        )

        sources[source_id] = Source(
            id=source_id,
            title=record["announcement"],
            publisher=record["bureau"],
            url=record["source_url"],
        )
        passages.append(
            Passage(
                id=passage_id,
                document_id=f"recruitment-{record_id}",
                document_title=title,
                title=title,
                category="招聘专业",
                text=text,
                source_ids=(source_id,),
            )
        )

    return tuple(passages), sources
