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


OrgSlug = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
ExhibitSlug = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
ExhibitTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class CreateExhibitRequest(BaseModel):
    """创建展项草稿。"""

    zone_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=36)]
    slug: ExhibitSlug
    title: ExhibitTitle


class UpdateVersionRequest(BaseModel):
    """更新草稿正文。"""

    body_json: dict[str, dict]
    contains_ai_draft: bool = False


class ApproveVersionRequest(BaseModel):
    """批准待审核版本的审核意见。"""

    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""


class WithdrawVersionRequest(BaseModel):
    """撤回当前发布版本。"""

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class ExhibitionOut(BaseModel):
    """机构工作区可见的展馆摘要。"""

    id: str
    slug: str
    title: str
    status: str
    created_at: str


class ContentVersionOut(BaseModel):
    """机构工作区可见的内容版本摘要。"""

    id: str
    exhibit_id: str
    version_number: int
    state: str
    body_json: dict
    contains_ai_draft: bool
    created_by: str
    submitted_by: str | None = None
    reviewed_by: str | None = None
    review_comment: str | None = None
    withdrawn_reason: str | None = None
    created_at: str
    submitted_at: str | None = None
    reviewed_at: str | None = None
    published_at: str | None = None
    withdrawn_at: str | None = None
