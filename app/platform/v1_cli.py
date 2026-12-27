"""计划 4 内容验证、导入和 V1 验收命令行。"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import TextIO

from sqlalchemy.orm import Session

from app.platform.db import SessionLocal
from app.platform.v1_content import V1ContentError, load_v1_content, validate_v1_content
from app.platform.v1_seeding import V1SeedError, inspect_v1_acceptance, seed_v1_content


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="铁路小课堂 V1 正式内容工具")
    sub = parser.add_subparsers(dest="command", required=True)

    validate_parser = sub.add_parser("validate", help="验证内容包结构")
    validate_parser.add_argument("--root", type=Path, default=None)

    seed_parser = sub.add_parser("seed", help="幂等导入正式内容")
    seed_parser.add_argument("--root", type=Path, default=None)
    seed_parser.add_argument("--org", required=True)
    seed_parser.add_argument("--editor-email", required=True)
    seed_parser.add_argument("--reviewer-email", required=True)
    seed_parser.add_argument("--publish", action="store_true")
    seed_parser.add_argument("--confirm-reviewed", action="store_true")

    acceptance_parser = sub.add_parser("acceptance", help="检查 V1 验收状态")
    acceptance_parser.add_argument("--root", type=Path, default=None)
    acceptance_parser.add_argument("--org", required=True)
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    session_factory: Callable[[], Session] = SessionLocal,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    output = stdout or sys.stdout
    error_output = stderr or sys.stderr
    args = build_parser().parse_args(argv)
    try:
        package = load_v1_content(args.root)
        if args.command == "validate":
            validate_v1_content(package)
            print(
                f"内容包有效：{len(package.zones)} 个展区，"
                f"{len(package.exhibits)} 个展项，{len(package.sources)} 个来源",
                file=output,
            )
            return 0
        if args.command == "seed":
            with session_factory() as db:
                result = seed_v1_content(
                    db,
                    package,
                    org_slug=args.org,
                    editor_email=args.editor_email,
                    reviewer_email=args.reviewer_email,
                    publish=args.publish,
                    confirm_reviewed=args.confirm_reviewed,
                )
            print(json.dumps(asdict(result), ensure_ascii=False, indent=2), file=output)
            return 0
        if args.command == "acceptance":
            with session_factory() as db:
                report = inspect_v1_acceptance(db, args.org, package)
            print(json.dumps(asdict(report), ensure_ascii=False, indent=2), file=output)
            return 0 if report.ready else 1
    except (V1ContentError, V1SeedError) as exc:
        print(str(exc), file=error_output)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
