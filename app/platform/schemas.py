"""展馆工作人员 API 的数据结构。"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


StaffEmail = Annotated[
    str,
    StringConstraints(strip_whitespace=True, to_lower=True, min_length=3, max_length=254),
]
StaffPassword = Annotated[
    str,
    StringConstraints(min_length=1, max_length=256),
]
StaffRegistrationPassword = Annotated[
    str,
    StringConstraints(min_length=10, max_length=128),
]


class StaffLoginRequest(BaseModel):
    """工作人员邮箱和密码。"""

    email: StaffEmail
    password: StaffPassword


class StaffRegisterRequest(BaseModel):
    """教师自助注册请求；角色由服务端固定决定，不能由客户端提交。"""

    model_config = ConfigDict(extra="forbid")

    email: StaffEmail
    password: StaffRegistrationPassword
    invite_code: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=128),
    ]


class TeacherRegistrationInfo(BaseModel):
    """公开注册页可见的机构与开关信息。"""

    enabled: bool
    invite_required: bool = True
    org_slug: str | None = None
    org_name: str | None = None


class StaffRegisterResponse(BaseModel):
    """教师注册结果，不返回密码或会话令牌。"""

    status: str
    message: str
    org_slug: str
    org_name: str
    role: str
    login_url: str


class StaffMemberOut(BaseModel):
    """机构负责人可查看的工作人员成员。"""

    id: str
    user_id: str
    email: str
    role: str
    created_at: str


class StaffMemberRoleUpdateRequest(BaseModel):
    """负责人可分配给普通工作人员的角色。"""

    model_config = ConfigDict(extra="forbid")

    role: Literal["teacher", "editor", "reviewer"]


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


ModeTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
ModeBody = Annotated[str, StringConstraints(strip_whitespace=True, max_length=30_000)]
SuggestedQuestion = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


class ModeContent(BaseModel):
    """单个讲解模式的正文，所有字段都有明确类型。"""

    title: ModeTitle
    body: ModeBody = ""
    suggested_questions: Annotated[list[SuggestedQuestion], Field(max_length=20)] = Field(
        default_factory=list
    )


class FourModeContent(BaseModel):
    """展项必须提供的大众、学生、深入、教师四种讲解结构。"""

    public: ModeContent
    student: ModeContent
    advanced: ModeContent
    teacher: ModeContent


class UpdateVersionRequest(BaseModel):
    """更新草稿正文。"""

    body_json: FourModeContent
    contains_ai_draft: bool = False
    source_ids: Annotated[list[Annotated[str, StringConstraints(min_length=1, max_length=36)]], Field(max_length=30)] | None = None


SourceTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
SourcePublisher = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
SourceUrl = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)]
SourceDate = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
SourceRights = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=2000)]


class SourceCreateRequest(BaseModel):
    """审核员或机构负责人录入的资料来源。"""

    title: SourceTitle
    publisher: SourcePublisher
    url: SourceUrl
    published_on: SourceDate
    accessed_on: SourceDate
    rights_basis: SourceRights


class SourceOut(BaseModel):
    """工作区可见的来源摘要。"""

    id: str
    title: str
    publisher: str
    url: str
    published_on: str
    accessed_on: str
    rights_basis: str
    review_state: str
    created_at: str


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
