"""计划 4 正式展项内容包的数据结构、加载和静态验证。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse


PUBLIC_MODES = ("public", "student", "advanced", "teacher")


class V1ContentError(ValueError):
    """正式内容包结构、来源或模式不满足发布前要求。"""


@dataclass(frozen=True, slots=True)
class V1Source:
    id: str
    title: str
    publisher: str
    url: str
    published_on: str
    accessed_on: str
    rights_basis: str


@dataclass(frozen=True, slots=True)
class V1Mode:
    title: str
    body: str
    suggested_questions: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class V1Zone:
    slug: str
    title: str


@dataclass(frozen=True, slots=True)
class V1Exhibit:
    slug: str
    zone_slug: str
    title: str
    source_ids: tuple[str, ...]
    modes: dict[str, V1Mode]
    contains_ai_draft: bool = True


@dataclass(frozen=True, slots=True)
class V1ContentPackage:
    slug: str
    title: str
    zones: tuple[V1Zone, ...]
    exhibits: tuple[V1Exhibit, ...]
    sources: dict[str, V1Source]


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise V1ContentError(f"缺少内容文件：{path}") from exc
    except json.JSONDecodeError as exc:
        raise V1ContentError(f"内容文件不是有效 JSON：{path}") from exc


def _require_text(value: object, label: str, *, minimum: int = 1) -> str:
    normalized = str(value or "").strip()
    if len(normalized) < minimum:
        raise V1ContentError(f"{label}长度不能少于 {minimum} 个字符")
    return normalized


def load_v1_content(root: Path | None = None) -> V1ContentPackage:
    """读取内容包；静态验证由 ``validate_v1_content`` 单独执行。"""

    content_root = root or Path(__file__).resolve().parents[2] / "data" / "exhibition_v1"
    source_payload = _read_json(content_root / "sources.json")
    exhibit_payload = _read_json(content_root / "exhibits.json")

    sources: dict[str, V1Source] = {}
    for raw in source_payload.get("sources", []):
        try:
            source = V1Source(
                id=_require_text(raw.get("id"), "来源 id"),
                title=_require_text(raw.get("title"), "来源标题"),
                publisher=_require_text(raw.get("publisher"), "来源发布机构"),
                url=_require_text(raw.get("url"), "来源链接"),
                published_on=_require_text(raw.get("published_on"), "来源发布日期"),
                accessed_on=_require_text(raw.get("accessed_on"), "来源访问日期"),
                rights_basis=_require_text(raw.get("rights_basis"), "来源权利依据"),
            )
        except AttributeError as exc:
            raise V1ContentError("来源条目格式无效") from exc
        if source.id in sources:
            raise V1ContentError(f"来源 id 重复：{source.id}")
        sources[source.id] = source

    exhibition = exhibit_payload.get("exhibition") or {}
    zones = tuple(
        V1Zone(
            slug=_require_text(raw.get("slug"), "展区 slug"),
            title=_require_text(raw.get("title"), "展区标题"),
        )
        for raw in exhibit_payload.get("zones", [])
    )

    exhibits: list[V1Exhibit] = []
    for raw in exhibit_payload.get("exhibits", []):
        slug = str(raw.get("slug") or "<unknown>").strip()
        raw_modes = raw.get("modes") or {}
        modes: dict[str, V1Mode] = {}
        for mode_name, mode_raw in raw_modes.items():
            questions = tuple(str(item).strip() for item in mode_raw.get("suggested_questions", []))
            modes[str(mode_name)] = V1Mode(
                title=str(mode_raw.get("title") or raw.get("title") or "").strip(),
                body=str(mode_raw.get("body") or "").strip(),
                suggested_questions=questions,
            )
        exhibits.append(
            V1Exhibit(
                slug=slug,
                zone_slug=str(raw.get("zone") or "").strip(),
                title=str(raw.get("title") or "").strip(),
                source_ids=tuple(str(item).strip() for item in raw.get("source_ids", [])),
                modes=modes,
                contains_ai_draft=raw.get("contains_ai_draft", True) is not False,
            )
        )

    return V1ContentPackage(
        slug=_require_text(exhibition.get("slug"), "展览 slug"),
        title=_require_text(exhibition.get("title"), "展览标题"),
        zones=zones,
        exhibits=tuple(exhibits),
        sources=sources,
    )


def validate_v1_content(package: V1ContentPackage) -> None:
    """验证正式 V1 内容包；失败信息可直接用于内容维护。"""

    zone_slugs = [zone.slug for zone in package.zones]
    if len(set(zone_slugs)) != len(zone_slugs):
        raise V1ContentError("展区 slug 重复")
    zone_set = set(zone_slugs)

    exhibit_slugs = [exhibit.slug for exhibit in package.exhibits]
    if len(set(exhibit_slugs)) != len(exhibit_slugs):
        raise V1ContentError("展项 slug 重复")

    for source in package.sources.values():
        parsed = urlparse(source.url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise V1ContentError(f"来源 {source.id} 链接必须是有效的 http 或 https 地址")
        normalized = source.rights_basis.strip()
        if normalized in {"未知", "unknown"} or len(normalized) < 8:
            raise V1ContentError(f"来源 {source.id} 权利依据不明确")

    for exhibit in package.exhibits:
        if exhibit.zone_slug not in zone_set:
            raise V1ContentError(f"展项 {exhibit.slug} 引用了不存在的展区")
        if not exhibit.source_ids:
            raise V1ContentError(f"展项 {exhibit.slug} 缺少资料来源")
        missing_sources = [item for item in exhibit.source_ids if item not in package.sources]
        if missing_sources:
            raise V1ContentError(
                f"展项 {exhibit.slug} 引用了不存在的来源：{', '.join(missing_sources)}"
            )
        for mode_name in PUBLIC_MODES:
            mode = exhibit.modes.get(mode_name)
            if mode is None:
                raise V1ContentError(f"展项 {exhibit.slug} 缺少 {mode_name} 模式")
            if len(mode.body) < 40:
                raise V1ContentError(f"展项 {exhibit.slug} 的 {mode_name} 模式正文过短")
            if len(mode.suggested_questions) < 2:
                raise V1ContentError(f"展项 {exhibit.slug} 的 {mode_name} 模式至少需要 2 个推荐问题")
            if any(len(question) < 4 for question in mode.suggested_questions):
                raise V1ContentError(f"展项 {exhibit.slug} 的 {mode_name} 模式推荐问题过短")

    if len(package.zones) != 4:
        raise V1ContentError("正式 V1 内容包必须包含 4 个展区")
    if len(package.exhibits) != 12:
        raise V1ContentError("正式 V1 内容包必须包含 12 个展项")
    zone_counts = {slug: 0 for slug in zone_set}
    for exhibit in package.exhibits:
        zone_counts[exhibit.zone_slug] += 1
    empty_zones = [slug for slug, count in zone_counts.items() if count == 0]
    if empty_zones:
        raise V1ContentError(f"以下展区没有展项：{', '.join(empty_zones)}")
