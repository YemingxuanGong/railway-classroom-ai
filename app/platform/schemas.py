"""展馆工作人员 API 的数据结构。"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, StringConstraints


StaffEmail = Annotated[
    str,
    StringConstraints(strip_whitespace=True, to_lower=True, min_length=3, max_length=254),
]
StaffPassword = Annotated[
    str,
    StringConstraints(min_length=1, max_length=256),
]


class StaffLoginRequest(BaseModel):
    """工作人员邮箱和密码。"""

    email: StaffEmail
    password: StaffPassword


class StaffMembershipSummary(BaseModel):
    """登录会话可见的机构角色。"""

    org_slug: str
    org_name: str
    role: str


class StaffAuthResponse(BaseModel):
    """登录和当前身份响应，不包含密码或数据库会话令牌。"""

    id: str
    email: str
    csrf_token: str
    is_platform_admin: bool
    memberships: list[StaffMembershipSummary]


class StaffLogoutResponse(BaseModel):
    """登出结果。"""

    status: str
