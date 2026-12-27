from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from app.platform.db_backup import (
    BackupError,
    backup_sqlite,
    restore_sqlite,
    verify_sqlite_backup,
)


CORE_TABLES = ("organizations", "users", "content_versions")


def _create_database(path: Path, slug: str = "hunan-demo") -> None:
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE organizations (id TEXT PRIMARY KEY, slug TEXT NOT NULL)")
        connection.execute("CREATE TABLE users (id TEXT PRIMARY KEY, email TEXT NOT NULL)")
        connection.execute("CREATE TABLE content_versions (id TEXT PRIMARY KEY, state TEXT NOT NULL)")
        connection.execute("INSERT INTO organizations VALUES ('org-1', ?)", (slug,))
        connection.execute("INSERT INTO users VALUES ('user-1', 'owner@example.invalid')")
        connection.execute("INSERT INTO content_versions VALUES ('version-1', 'published')")


def test_backup_and_verify_sqlite_database(tmp_path: Path) -> None:
    source = tmp_path / "platform.db"
    backup = tmp_path / "backups" / "platform-backup.sqlite3"
    _create_database(source)

    info = backup_sqlite(source, backup)

    assert backup.exists()
    assert info.path == backup.resolve()
    assert info.byte_count == backup.stat().st_size
    assert info.integrity == "ok"
    assert info.core_tables == CORE_TABLES
    verified = verify_sqlite_backup(backup)
    assert verified.integrity == "ok"
    with closing(sqlite3.connect(backup)) as connection:
        assert connection.execute("SELECT slug FROM organizations").fetchone() == ("hunan-demo",)


def test_restore_requires_confirmation_and_restores_original_rows(tmp_path: Path) -> None:
    source = tmp_path / "platform.db"
    backup = tmp_path / "platform-backup.sqlite3"
    _create_database(source, slug="original")
    backup_sqlite(source, backup)

    with closing(sqlite3.connect(source)) as connection:
        connection.execute("UPDATE organizations SET slug = 'changed'")
        connection.commit()

    with pytest.raises(BackupError, match="确认"):
        restore_sqlite(backup, source, confirm=False)
    with closing(sqlite3.connect(source)) as connection:
        assert connection.execute("SELECT slug FROM organizations").fetchone() == ("changed",)

    info = restore_sqlite(backup, source, confirm=True)
    assert info.integrity == "ok"
    with closing(sqlite3.connect(source)) as connection:
        assert connection.execute("SELECT slug FROM organizations").fetchone() == ("original",)


def test_verify_rejects_non_database_and_missing_core_tables(tmp_path: Path) -> None:
    invalid = tmp_path / "invalid.sqlite3"
    invalid.write_text("not sqlite", encoding="utf-8")
    with pytest.raises(BackupError, match="数据库"):
        verify_sqlite_backup(invalid)

    incomplete = tmp_path / "incomplete.sqlite3"
    with closing(sqlite3.connect(incomplete)) as connection:
        connection.execute("CREATE TABLE unrelated (id TEXT)")
        connection.commit()
    with pytest.raises(BackupError, match="核心表"):
        verify_sqlite_backup(incomplete)


def test_backup_requires_existing_source(tmp_path: Path) -> None:
    with pytest.raises(BackupError, match="不存在"):
        backup_sqlite(tmp_path / "missing.db", tmp_path / "backup.sqlite3")
