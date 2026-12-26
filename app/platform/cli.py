"""平台管理员初始化工作人员、机构和角色的命令。"""

from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.platform.db import SessionLocal
from app.platform.models import Membership, MembershipRole, Organization, User
from app.platform.security import hash_password


VALID_ROLES = {role.value for role in MembershipRole}


def _exit(message: str, code: int = 1) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(code)


def create_org(args: argparse.Namespace) -> None:
    with SessionLocal() as db:
        organization = Organization(
            slug=args.slug.strip().lower(),
            name=args.name.strip(),
            license_status="pilot",
            daily_ai_quota=args.daily_ai_quota,
            monthly_budget_cents=args.monthly_budget_cents,
        )
        db.add(organization)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            _exit("机构 slug 已存在，请换一个 slug")
        print(f"机构已创建：{organization.slug}（id={organization.id}）")


def create_staff(args: argparse.Namespace) -> None:
    email = args.email.strip().lower()
    password = getpass.getpass("工作人员密码：")
    if not password:
        _exit("密码不能为空")
    confirmed = getpass.getpass("再次输入密码：")
    if password != confirmed:
        _exit("两次输入的密码不一致")

    with SessionLocal() as db:
        user = User(
            email=email,
            password_hash=hash_password(password),
            is_platform_admin=args.platform_admin,
        )
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            _exit("该邮箱已存在")
        print(f"工作人员已创建：{user.email}（id={user.id}）")


def assign_role(args: argparse.Namespace) -> None:
    role = args.role.strip().lower()
    if role not in VALID_ROLES:
        _exit(f"角色必须是：{', '.join(sorted(VALID_ROLES))}")

    with SessionLocal() as db:
        organization = db.execute(
            select(Organization).where(Organization.slug == args.org.strip().lower())
        ).scalar_one_or_none()
        if organization is None:
            _exit("机构不存在")
        user = db.execute(
            select(User).where(User.email == args.email.strip().lower())
        ).scalar_one_or_none()
        if user is None:
            _exit("工作人员邮箱不存在")

        membership = db.execute(
            select(Membership).where(
                Membership.organization_id == organization.id,
                Membership.user_id == user.id,
            )
        ).scalar_one_or_none()
        if membership is None:
            membership = Membership(
                organization_id=organization.id,
                user_id=user.id,
                role=role,
            )
            db.add(membership)
        else:
            membership.role = role
        db.commit()
        print(f"角色已设置：{user.email} 在 {organization.slug} 为 {role}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="展馆平台工作人员管理命令")
    subparsers = parser.add_subparsers(dest="command", required=True)

    create_org_parser = subparsers.add_parser("create-org")
    create_org_parser.add_argument("--slug", required=True)
    create_org_parser.add_argument("--name", required=True)
    create_org_parser.add_argument("--daily-ai-quota", type=int, default=500)
    create_org_parser.add_argument("--monthly-budget-cents", type=int, default=50000)
    create_org_parser.set_defaults(func=create_org)

    create_staff_parser = subparsers.add_parser("create-staff")
    create_staff_parser.add_argument("--email", required=True)
    create_staff_parser.add_argument("--platform-admin", action="store_true")
    create_staff_parser.set_defaults(func=create_staff)

    assign_role_parser = subparsers.add_parser("assign-role")
    assign_role_parser.add_argument("--email", required=True)
    assign_role_parser.add_argument("--org", required=True)
    assign_role_parser.add_argument("--role", required=True)
    assign_role_parser.set_defaults(func=assign_role)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
