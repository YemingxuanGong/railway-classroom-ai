"""公开接口共用的匿名限流与容错统计辅助函数。"""

from __future__ import annotations

import logging

from fastapi import HTTPException, Request, status
from sqlalchemy.orm import Session

from app.platform.quota import (
    IdentitySecretMissing,
    PublicIdentity,
    QuotaExceeded,
    check_public_rate,
)


logger = logging.getLogger(__name__)


def check_public_request_rate(request: Request, db: Session, action: str) -> None:
    """按匿名访客标识检查公开操作频率，不保存原始 IP。"""

    try:
        identity = PublicIdentity.from_request(request)
        check_public_rate(db, identity, action)
    except IdentitySecretMissing as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="公开访问保护尚未配置，请稍后重试。",
        ) from exc
    except QuotaExceeded as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="请求过于频繁，请稍后再试。",
        ) from exc


def record_public_stat(db: Session, callback) -> None:
    """匿名计数失败时回滚统计事务，不阻断公开内容读取。"""

    try:
        callback()
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.warning("匿名统计写入失败，已跳过本次计数：%s", type(exc).__name__)
