from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from pwdlib import PasswordHash

from app.platform.models import StaffSession, utcnow


password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """返回适合入库的 Argon2 哈希。"""

    return password_hash.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    """安全地校验密码，不泄露哈希不匹配的原因。"""

    return password_hash.verify(password, encoded)


def create_staff_session(db, user_id: str) -> tuple[str, StaffSession]:
    """创建 8 小时工作人员会话，返回原始 Cookie 令牌和数据库记录。"""

    raw_token = secrets.token_urlsafe(32)
    session = StaffSession(
        user_id=user_id,
        token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
        csrf_token=secrets.token_urlsafe(32),
        expires_at=utcnow() + timedelta(hours=8),
    )
    db.add(session)
    db.flush()
    return raw_token, session
