"""Render 启动前执行数据库迁移，不影响未配置数据库的本地启动。"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.platform.models import Membership, MembershipRole, Organization, User
from app.platform.security import hash_password


@dataclass(frozen=True, slots=True)
class BootstrapResult:
    created_organization: bool
    created_accounts: int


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


def _get_or_create_user(db: Session, email: str, password: str) -> tuple[User, bool]:
    normalized_email = email.strip().lower()
    user = db.query(User).filter_by(email=normalized_email).one_or_none()
    if user is not None:
        return user, False
    user = User(email=normalized_email, password_hash=hash_password(password))
    db.add(user)
    db.flush()
    return user, True


def bootstrap_from_environment(
    db: Session,
    environment: Mapping[str, str],
) -> BootstrapResult:
    """用 Render 临时环境变量幂等创建首个机构和两个账号。"""

    owner_password = environment.get("BOOTSTRAP_OWNER_PASSWORD", "")
    editor_password = environment.get("BOOTSTRAP_EDITOR_PASSWORD", "")
    if not owner_password and not editor_password:
        return BootstrapResult(created_organization=False, created_accounts=0)
    if not owner_password or not editor_password:
        raise ValueError("初始化账号时必须同时提供 owner 和 editor 密码")
    if len(owner_password) < 10 or len(editor_password) < 10:
        raise ValueError("初始化账号密码至少需要 10 个字符")

    slug = environment.get("BOOTSTRAP_ORG_SLUG", "hunan-demo").strip()
    name = environment.get(
        "BOOTSTRAP_ORG_NAME", "湖南铁路装备科普虚拟展"
    ).strip()
    owner_email = environment.get(
        "BOOTSTRAP_OWNER_EMAIL", "owner@hunan-demo.local"
    ).strip()
    editor_email = environment.get(
        "BOOTSTRAP_EDITOR_EMAIL", "editor@hunan-demo.local"
    ).strip()
    if not all((slug, name, owner_email, editor_email)):
        raise ValueError("初始化机构或账号名称不能为空")

    organization = db.query(Organization).filter_by(slug=slug).one_or_none()
    created_organization = organization is None
    if organization is None:
        organization = Organization(slug=slug, name=name)
        db.add(organization)
        db.flush()

    accounts = (
        (owner_email, owner_password, MembershipRole.OWNER.value),
        (editor_email, editor_password, MembershipRole.EDITOR.value),
    )
    created_accounts = 0
    for email, password, role in accounts:
        user, created = _get_or_create_user(db, email, password)
        created_accounts += int(created)
        membership = db.query(Membership).filter_by(
            organization_id=organization.id,
            user_id=user.id,
        ).one_or_none()
        if membership is None:
            db.add(
                Membership(
                    organization_id=organization.id,
                    user_id=user.id,
                    role=role,
                )
            )
    db.commit()
    return BootstrapResult(
        created_organization=created_organization,
        created_accounts=created_accounts,
    )


if __name__ == "__main__":
    run_migrations(os.getenv("DATABASE_URL"))
