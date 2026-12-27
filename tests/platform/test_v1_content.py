from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.platform.v1_content import (
    V1ContentError,
    V1ContentPackage,
    load_v1_content,
    validate_v1_content,
)


ROOT = Path(__file__).resolve().parents[2]


def test_v1_content_package_has_four_zones_twelve_exhibits_and_four_modes() -> None:
    package = load_v1_content(ROOT / "data" / "exhibition_v1")

    assert package.title == "湖南铁路装备科普虚拟展"
    assert len(package.zones) == 4
    assert len(package.exhibits) == 12
    assert len({exhibit.slug for exhibit in package.exhibits}) == 12
    assert {exhibit.zone_slug for exhibit in package.exhibits} == {
        "locomotive-power",
        "emu-components",
        "track-manufacturing",
        "safety-future",
    }
    for exhibit in package.exhibits:
        assert set(exhibit.modes) == {"public", "student", "advanced", "teacher"}
        assert exhibit.contains_ai_draft is True
        assert exhibit.source_ids
        for mode in exhibit.modes.values():
            assert len(mode.body) >= 40
            assert len(mode.suggested_questions) >= 2
            assert all(len(question) >= 4 for question in mode.suggested_questions)


def test_v1_sources_have_public_links_and_rights_basis() -> None:
    package = load_v1_content(ROOT / "data" / "exhibition_v1")

    assert len(package.sources) >= 12
    for source in package.sources.values():
        assert source.url.startswith(("http://", "https://"))
        assert source.published_on
        assert source.accessed_on == "2026-12-29"
        assert source.rights_basis
        assert "未知" not in source.rights_basis
        assert len(source.rights_basis) >= 8


def _write_package(tmp_path: Path, *, exhibits: list[dict], sources: list[dict] | None = None) -> Path:
    root = tmp_path / "package"
    root.mkdir()
    (root / "sources.json").write_text(
        json.dumps(
            {
                "version": 1,
                "sources": sources
                or [
                    {
                        "id": "S1",
                        "title": "公开来源",
                        "publisher": "公开机构",
                        "url": "https://example.com/source",
                        "published_on": "2026-01-01",
                        "accessed_on": "2026-12-29",
                        "rights_basis": "用于核对公开事实，正文为项目自行概括。",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (root / "exhibits.json").write_text(
        json.dumps(
            {
                "version": 1,
                "exhibition": {"slug": "v1-test", "title": "测试展"},
                "zones": [{"slug": zone, "title": zone} for zone in sorted({x["zone"] for x in exhibits})],
                "exhibits": exhibits,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return root


def _mode(title: str) -> dict:
    return {
        "title": title,
        "body": f"{title}正文用于核对公开铁路知识，围绕展项说明基本事实、适用范围、安全边界和课堂学习任务。",
        "suggested_questions": ["这个展项说明什么？", "它在实际铁路中有什么作用？"],
    }


def _exhibit(slug: str = "demo", *, zone: str = "zone", sources: list[str] | None = None) -> dict:
    return {
        "slug": slug,
        "zone": zone,
        "title": "测试展项",
        "source_ids": sources or ["S1"],
        "contains_ai_draft": True,
        "modes": {name: _mode(name) for name in ("public", "student", "advanced", "teacher")},
    }


def test_duplicate_exhibit_slugs_are_rejected(tmp_path: Path) -> None:
    package = load_v1_content(_write_package(tmp_path, exhibits=[_exhibit("same"), _exhibit("same")]))

    with pytest.raises(V1ContentError, match="重复"):
        validate_v1_content(package)


def test_unknown_source_is_rejected(tmp_path: Path) -> None:
    package = load_v1_content(_write_package(tmp_path, exhibits=[_exhibit(sources=["missing"])]))

    with pytest.raises(V1ContentError, match="来源"):
        validate_v1_content(package)


def test_missing_teacher_mode_is_rejected(tmp_path: Path) -> None:
    exhibit = _exhibit()
    del exhibit["modes"]["teacher"]
    package = load_v1_content(_write_package(tmp_path, exhibits=[exhibit]))

    with pytest.raises(V1ContentError, match="teacher"):
        validate_v1_content(package)


def test_validator_rejects_unknown_zone(tmp_path: Path) -> None:
    package = load_v1_content(_write_package(tmp_path, exhibits=[_exhibit(zone="missing-zone")]))

    with pytest.raises(V1ContentError, match="展区"):
        validate_v1_content(package)


def test_package_rejects_unknown_rights_basis(tmp_path: Path) -> None:
    package = load_v1_content(
        _write_package(
            tmp_path,
            exhibits=[_exhibit()],
            sources=[
                {
                    "id": "S1",
                    "title": "公开来源",
                    "publisher": "公开机构",
                    "url": "https://example.com/source",
                    "published_on": "2026-01-01",
                    "accessed_on": "2026-12-29",
                    "rights_basis": "未知",
                }
            ],
        )
    )

    with pytest.raises(V1ContentError, match="权利"):
        validate_v1_content(package)
