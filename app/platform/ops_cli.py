"""计划 4 本地备份、恢复和预算演练命令。"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import TextIO

from app.platform.db_backup import (
    BackupError,
    backup_sqlite,
    restore_sqlite,
    verify_sqlite_backup,
)
from app.platform.drills import run_budget_drill


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="铁路小课堂本地运维工具")
    sub = parser.add_subparsers(dest="command", required=True)

    backup = sub.add_parser("backup-sqlite", help="备份本地 SQLite 数据库")
    backup.add_argument("--source", type=Path, required=True)
    backup.add_argument("--output", type=Path, required=True)

    verify = sub.add_parser("verify-backup", help="验证 SQLite 备份")
    verify.add_argument("--path", type=Path, required=True)

    restore = sub.add_parser("restore-sqlite", help="恢复 SQLite 数据库")
    restore.add_argument("--backup", type=Path, required=True)
    restore.add_argument("--target", type=Path, required=True)
    restore.add_argument("--confirm", action="store_true")

    sub.add_parser("budget-drill", help="在内存数据库验证预算熔断")
    return parser


def _serializable(info) -> dict[str, object]:
    payload = asdict(info)
    payload["path"] = str(info.path)
    return payload


def main(
    argv: Sequence[str] | None = None,
    *,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    output = stdout or sys.stdout
    error_output = stderr or sys.stderr
    args = build_parser().parse_args(argv)
    try:
        if args.command == "backup-sqlite":
            print(json.dumps(_serializable(backup_sqlite(args.source, args.output)), ensure_ascii=False, indent=2), file=output)
            return 0
        if args.command == "verify-backup":
            print(json.dumps(_serializable(verify_sqlite_backup(args.path)), ensure_ascii=False, indent=2), file=output)
            return 0
        if args.command == "restore-sqlite":
            if not args.confirm:
                raise BackupError("恢复会覆盖目标数据库，必须提供 --confirm")
            print(
                json.dumps(
                    _serializable(restore_sqlite(args.backup, args.target, confirm=True)),
                    ensure_ascii=False,
                    indent=2,
                ),
                file=output,
            )
            return 0
        if args.command == "budget-drill":
            print(json.dumps(asdict(run_budget_drill()), ensure_ascii=False, indent=2), file=output)
            return 0
    except BackupError as exc:
        print(str(exc), file=error_output)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
