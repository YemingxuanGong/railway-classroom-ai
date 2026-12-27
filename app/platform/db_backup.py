"""SQLite 本地数据库备份、完整性验证与确认式恢复。"""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


class BackupError(RuntimeError):
    """备份、验证或恢复不能安全完成。"""


CORE_TABLES = ("organizations", "users", "content_versions")


@dataclass(frozen=True, slots=True)
class BackupInfo:
    path: Path
    byte_count: int
    integrity: str
    core_tables: tuple[str, ...]


def _connect_read_only(path: Path) -> sqlite3.Connection:
    uri = f"{path.resolve().as_uri()}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def verify_sqlite_backup(path: Path) -> BackupInfo:
    """验证 SQLite 完整性并确认计划 4 恢复所需的机构、用户和内容版本表存在。"""

    backup_path = Path(path).resolve()
    if not backup_path.exists():
        raise BackupError("备份文件不存在")
    if not backup_path.is_file():
        raise BackupError("备份路径不是文件")
    try:
        with closing(_connect_read_only(backup_path)) as connection:
            integrity_row = connection.execute("PRAGMA integrity_check").fetchone()
            integrity = str(integrity_row[0] if integrity_row else "unknown")
            if integrity != "ok":
                raise BackupError("备份数据库完整性检查未通过")
            existing_tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
    except sqlite3.DatabaseError as exc:
        raise BackupError("文件不是有效的 SQLite 数据库") from exc

    missing = [table for table in CORE_TABLES if table not in existing_tables]
    if missing:
        raise BackupError(f"备份缺少核心表：{', '.join(missing)}")
    return BackupInfo(
        path=backup_path,
        byte_count=backup_path.stat().st_size,
        integrity=integrity,
        core_tables=CORE_TABLES,
    )


def _copy_sqlite(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with closing(_connect_read_only(source)) as source_connection:
        with closing(sqlite3.connect(destination)) as destination_connection:
            source_connection.backup(destination_connection)
            destination_connection.commit()


def backup_sqlite(source: Path, output: Path) -> BackupInfo:
    """使用 SQLite backup API 创建一致性副本，并在原子替换前验证。"""

    source_path = Path(source).resolve()
    output_path = Path(output).resolve()
    if not source_path.exists():
        raise BackupError("源数据库不存在")
    if not source_path.is_file():
        raise BackupError("源数据库路径不是文件")
    if source_path == output_path:
        raise BackupError("备份输出不能覆盖正在读取的源数据库")

    temp_path = output_path.with_name(f".{output_path.name}.tmp")
    try:
        if temp_path.exists():
            temp_path.unlink()
        _copy_sqlite(source_path, temp_path)
        verify_sqlite_backup(temp_path)
        os.replace(temp_path, output_path)
    except BackupError:
        if temp_path.exists():
            temp_path.unlink()
        raise
    except (OSError, sqlite3.DatabaseError) as exc:
        if temp_path.exists():
            temp_path.unlink()
        raise BackupError("创建 SQLite 备份失败") from exc
    return verify_sqlite_backup(output_path)


def restore_sqlite(backup: Path, target: Path, *, confirm: bool) -> BackupInfo:
    """仅在显式确认后把已验证备份恢复到目标；调用前应停止写入服务。"""

    if not confirm:
        raise BackupError("恢复会覆盖目标数据库，必须显式确认")
    backup_path = Path(backup).resolve()
    target_path = Path(target).resolve()
    verify_sqlite_backup(backup_path)
    if backup_path == target_path:
        raise BackupError("备份文件和恢复目标不能是同一文件")

    temp_path = target_path.with_name(f".{target_path.name}.restore.tmp")
    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if temp_path.exists():
            temp_path.unlink()
        _copy_sqlite(backup_path, temp_path)
        verify_sqlite_backup(temp_path)
        # 恢复时目标文件通常已经存在。通过 SQLite backup API 写入目标可保留
        # 数据库事务边界，也避免 Windows 对已存在文件原子替换的句柄限制。
        _copy_sqlite(temp_path, target_path)
        temp_path.unlink()
    except BackupError:
        if temp_path.exists():
            temp_path.unlink()
        raise
    except (OSError, sqlite3.DatabaseError) as exc:
        if temp_path.exists():
            temp_path.unlink()
        raise BackupError("恢复 SQLite 数据库失败；请确认目标数据库未被占用") from exc
    return verify_sqlite_backup(target_path)
