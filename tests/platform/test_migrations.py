from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def _run_upgrade(database_url: str) -> None:
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")


def test_migration_creates_platform_tables(tmp_path):
    database_url = f"sqlite+pysqlite:///{tmp_path / 'migration.db'}"
    _run_upgrade(database_url)

    engine = create_engine(database_url)
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())

    assert {
        "organizations",
        "users",
        "memberships",
        "staff_sessions",
        "exhibitions",
        "zones",
        "exhibits",
        "source_records",
        "content_versions",
        "content_version_sources",
        "review_actions",
        "conflict_groups",
        "audit_logs",
        "staff_login_attempts",
        "exhibit_usage_counters",
        "feedback_type_daily_counters",
    } <= table_names


def test_migration_preserves_version_and_membership_constraints(tmp_path):
    database_url = f"sqlite+pysqlite:///{tmp_path / 'migration.db'}"
    _run_upgrade(database_url)

    engine = create_engine(database_url)
    inspector = inspect(engine)

    membership_constraints = inspector.get_unique_constraints("memberships")
    version_constraints = inspector.get_unique_constraints("content_versions")
    membership_names = {constraint["name"] for constraint in membership_constraints}
    version_names = {constraint["name"] for constraint in version_constraints}

    assert "uq_membership_user_org" in membership_names
    assert "uq_content_version_exhibit_number" in version_names


def test_anonymous_stats_migration_can_downgrade_and_reapply(tmp_path):
    database_url = f"sqlite+pysqlite:///{tmp_path / 'migration-roundtrip.db'}"
    _run_upgrade(database_url)
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)

    command.downgrade(config, "20261228_0008")
    engine = create_engine(database_url)
    downgraded_tables = set(inspect(engine).get_table_names())
    engine.dispose()
    assert "exhibit_usage_counters" not in downgraded_tables
    assert "feedback_type_daily_counters" not in downgraded_tables

    command.upgrade(config, "head")
    engine = create_engine(database_url)
    upgraded_tables = set(inspect(engine).get_table_names())
    engine.dispose()
    assert "exhibit_usage_counters" in upgraded_tables
    assert "feedback_type_daily_counters" in upgraded_tables
