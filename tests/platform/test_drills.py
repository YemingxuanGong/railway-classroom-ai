from __future__ import annotations

import os
from contextlib import closing
from datetime import datetime, timezone
import sqlite3

from app.platform.drills import run_budget_drill
from app.platform.ops_cli import main as ops_main


def test_budget_drill_blocks_org_and_platform_without_leaking_environment() -> None:
    before = os.environ.get("PLATFORM_MONTHLY_BUDGET_CENTS")

    result = run_budget_drill(datetime(2026, 12, 29, 8, 0, tzinfo=timezone.utc))

    assert result.first_reservation_succeeded is True
    assert result.organization_cap_blocked is True
    assert result.platform_cap_blocked is True
    assert os.environ.get("PLATFORM_MONTHLY_BUDGET_CENTS") == before


def _create_database(path) -> None:
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE organizations (id TEXT PRIMARY KEY, slug TEXT NOT NULL)")
        connection.execute("CREATE TABLE users (id TEXT PRIMARY KEY, email TEXT NOT NULL)")
        connection.execute("CREATE TABLE content_versions (id TEXT PRIMARY KEY, state TEXT NOT NULL)")
        connection.execute("INSERT INTO organizations VALUES ('org-1', 'original')")
        connection.execute("INSERT INTO users VALUES ('user-1', 'owner@example.invalid')")
        connection.execute("INSERT INTO content_versions VALUES ('version-1', 'published')")
        connection.commit()


def test_ops_cli_backup_verify_restore_and_budget_drill(tmp_path, capsys) -> None:
    source = tmp_path / "platform.db"
    backup = tmp_path / "backup.sqlite3"
    _create_database(source)

    assert ops_main(["backup-sqlite", "--source", str(source), "--output", str(backup)]) == 0
    assert backup.exists()
    assert '"integrity": "ok"' in capsys.readouterr().out

    assert ops_main(["verify-backup", "--path", str(backup)]) == 0
    assert '"integrity": "ok"' in capsys.readouterr().out

    with closing(sqlite3.connect(source)) as connection:
        connection.execute("UPDATE organizations SET slug = 'changed'")
        connection.commit()
    assert ops_main(["restore-sqlite", "--backup", str(backup), "--target", str(source)]) == 1
    assert "confirm" in capsys.readouterr().err
    assert ops_main(
        ["restore-sqlite", "--backup", str(backup), "--target", str(source), "--confirm"]
    ) == 0
    with closing(sqlite3.connect(source)) as connection:
        assert connection.execute("SELECT slug FROM organizations").fetchone() == ("original",)

    assert ops_main(["budget-drill"]) == 0
    output = capsys.readouterr().out
    assert '"organization_cap_blocked": true' in output
    assert '"platform_cap_blocked": true' in output
