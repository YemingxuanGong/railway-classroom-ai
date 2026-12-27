from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def _text(relative: str) -> str:
    path = ROOT / relative
    assert path.exists(), relative
    return path.read_text(encoding="utf-8")


def test_operations_hardening_covers_backup_rollback_budget_and_incidents() -> None:
    text = _text("docs/exhibition-operations-hardening.md")
    for phrase in (
        "Render PostgreSQL",
        "pg_dump",
        "--format=custom",
        "pg_restore",
        "隔离数据库",
        "alembic current",
        "应用回滚",
        "不回滚数据库",
        "预算熔断",
        "DeepSeek",
        "书面",
        "24 小时",
        "90 天",
        "美国俄勒冈",
        "保存期限",
        "事故",
        "ops_cli budget-drill",
    ):
        assert phrase in text


def test_pilot_kit_covers_four_weeks_rights_contract_privacy_and_v1_acceptance() -> None:
    text = _text("docs/exhibition-pilot-kit.md")
    for phrase in (
        "4 周试点",
        "第 1 周",
        "第 4 周",
        "内容授权",
        "只读",
        "不收集学生答案",
        "不收集学生姓名",
        "3 个试点",
        "至少 2 个",
        "年度授权",
        "20 万元",
        "v1_cli acceptance",
        "现场验证",
    ):
        assert phrase in text


def test_readme_and_runbook_link_plan4_operations() -> None:
    readme = _text("README.md")
    runbook = _text("docs/exhibition-admin-runbook.md")
    for phrase in ("/privacy", "data/exhibition_v1", "v1_cli", "ops_cli", "计划 4"):
        assert phrase in readme
    for phrase in ("隐私说明", "v1_cli", "ops_cli", "备份", "预算"):
        assert phrase in runbook
