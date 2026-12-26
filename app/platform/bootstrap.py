"""Render 启动前执行数据库迁移，不影响未配置数据库的本地启动。"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from typing import Any


def run_migrations(
    database_url: str | None,
    *,
    runner: Callable[..., Any] = subprocess.run,
) -> bool:
    """仅在显式提供 DATABASE_URL 时运行 Alembic，返回是否执行。"""

    if not database_url:
        return False
    runner(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        check=True,
    )
    return True


if __name__ == "__main__":
    run_migrations(os.getenv("DATABASE_URL"))
