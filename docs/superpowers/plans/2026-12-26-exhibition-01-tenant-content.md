# 展馆 AI 讲解助手计划 1：机构、权限与内容治理 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 建立机构隔离、工作人员登录、角色权限、展项内容版本、编辑审核分离、撤回恢复和审计日志，形成后续访客问答与教师功能可依赖的稳定基础。

**Architecture:** 在现有 FastAPI 项目中增加 `app/platform` 子系统。本地与测试使用 SQLite，生产通过 `DATABASE_URL` 使用 PostgreSQL；SQLAlchemy 和 Alembic 管理模型与迁移。公开访客接口在后续计划实现，本计划只提供工作人员工作区。

**Tech Stack:** Python 3.12、FastAPI、SQLAlchemy 2、Alembic、SQLite、PostgreSQL、`pwdlib[argon2]`、pytest、原生 HTML/CSS/JavaScript。

**Spec:** `docs/superpowers/specs/2026-12-26-exhibition-ai-v1-design.md`

## Global Constraints

- 保留当前 `/api/retrieve`、`/api/qa`、`/api/documents/parse` 和现有 60 项测试行为。
- 所有机构业务表必须带 `organization_id`；资源查询必须同时限制机构，不能只在页面隐藏。
- 提交版本的编辑账号与批准版本的审核账号必须是不同用户。
- 已发布内容版本不可修改；修改通过新建版本完成。
- AI 草稿可以进入待审核状态，不能跳过审核直接发布。
- 来源缺少合法链接或权利依据时不能批准发布。
- 访客不建立账号；工作人员账号仅保存邮箱、密码哈希、角色和审计信息。
- 本计划不接入支付、公开问答、教师任务、PWA 或私有化部署。
- 密码使用 Argon2；会话令牌只保存哈希；工作人员 Cookie 使用 `HttpOnly`、`SameSite=Lax`，生产环境启用 `Secure`。
- 所有写请求必须携带会话 CSRF 令牌。
- 每个任务先写失败测试，再写最小实现，测试通过后提交。

---

## File Structure

- `app/platform/db.py`：数据库 URL、引擎、会话工厂和 FastAPI 会话依赖。
- `app/platform/models.py`：机构、用户、成员、会话、展项、版本、来源、冲突组和审计模型。
- `app/platform/security.py`：密码哈希、随机令牌、会话创建和校验。
- `app/platform/dependencies.py`：当前用户、当前机构、角色和 CSRF 校验依赖。
- `app/platform/content_service.py`：版本生命周期、审核、冲突、撤回和恢复。
- `app/platform/schemas.py`：工作人员 API 请求响应模型。
- `app/platform/admin_router.py`：工作人员登录与管理接口。
- `app/platform/cli.py`：平台管理员创建机构、工作人员和分配角色的命令。
- `app/platform/__init__.py`：平台模块入口。
- `app/main.py`：注册平台路由和工作人员页面。
- `alembic.ini`、`migrations/`：数据库迁移环境。
- `public/admin.html`、`public/admin.js`、`public/admin.css`：机构工作区页面。
- `tests/platform/`：数据库、权限、版本、机构隔离与浏览器测试。
- `docs/exhibition-admin-runbook.md`：本地迁移、管理员初始化和工作区操作说明。

### Task 1: 数据库基础与测试会话

**Files:**
- Modify: `requirements.txt`
- Create: `app/platform/__init__.py`
- Create: `app/platform/db.py`
- Create: `tests/platform/conftest.py`
- Create: `tests/platform/test_db.py`

**Interfaces:**
- Produces: `Base`、`create_database_engine(url: str)`、`create_session_factory(engine)`、`get_session()`。
- Produces pytest fixture `db_session`，后续所有服务测试使用同一会话接口。

- [ ] **Step 1: 添加运行依赖**

在 `requirements.txt` 增加：

```text
SQLAlchemy>=2.0,<3.0
alembic>=1.14,<2.0
psycopg[binary]>=3.2,<4.0
pwdlib[argon2]>=0.2,<1.0
```

- [ ] **Step 2: 编写数据库失败的测试**

创建 `tests/platform/test_db.py`：

```python
from sqlalchemy import text

from app.platform.db import create_database_engine


def test_sqlite_engine_can_execute_a_query(tmp_path):
    engine = create_database_engine(f"sqlite+pysqlite:///{tmp_path / 'test.db'}")
    with engine.connect() as connection:
        assert connection.execute(text("select 1")).scalar_one() == 1
```

创建 `tests/platform/conftest.py` 的初始内容：

```python
import pytest
from sqlalchemy.orm import sessionmaker

from app.platform.db import Base, create_database_engine


@pytest.fixture
def db_session(tmp_path):
    engine = create_database_engine(f"sqlite+pysqlite:///{tmp_path / 'platform.db'}")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as session:
        yield session
    Base.metadata.drop_all(engine)
```

- [ ] **Step 3: 运行并确认失败**

Run: `python -m pytest tests/platform/test_db.py -q`  
Expected: FAIL，提示 `app.platform.db` 不存在。

- [ ] **Step 4: 实现最小数据库模块**

创建 `app/platform/db.py`：

```python
from collections.abc import Generator
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


def create_database_engine(url: str):
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


def create_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+pysqlite:///./data/platform.db")
ENGINE = create_database_engine(DATABASE_URL)
SessionLocal = create_session_factory(ENGINE)


def get_session() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session
```

- [ ] **Step 5: 运行测试并提交**

Run: `python -m pytest tests/platform/test_db.py -q`  
Expected: `1 passed`。

```bash
git add requirements.txt app/platform tests/platform
git commit -m "feat: 建立展馆平台数据库基础"
```

### Task 2: 机构、成员和会话模型

**Files:**
- Create: `app/platform/models.py`
- Modify: `tests/platform/conftest.py`
- Create: `tests/platform/test_models.py`

**Interfaces:**
- Produces enums：`MembershipRole` 取值为 `owner/editor/reviewer/teacher`。
- Produces models：`Organization`、`User`、`Membership`、`StaffSession`。
- 所有 ID 使用 36 字符 UUID 字符串；时间使用 UTC。

- [ ] **Step 1: 编写机构成员关系失败测试**

创建 `tests/platform/test_models.py`：

```python
from app.platform.models import Membership, MembershipRole, Organization, User


def test_user_can_have_a_role_in_an_organization(db_session):
    organization = Organization(slug="demo", name="虚拟展馆")
    user = User(email="teacher@example.invalid", password_hash="hash")
    db_session.add_all([organization, user])
    db_session.flush()
    db_session.add(
        Membership(
            organization_id=organization.id,
            user_id=user.id,
            role=MembershipRole.TEACHER.value,
        )
    )
    db_session.commit()

    stored = db_session.query(Membership).one()
    assert stored.organization_id == organization.id
    assert stored.role == "teacher"
```

- [ ] **Step 2: 运行并确认失败**

Run: `python -m pytest tests/platform/test_models.py -q`  
Expected: FAIL，提示 `models` 或 `Organization` 不存在。

- [ ] **Step 3: 实现机构与身份模型**

创建 `app/platform/models.py`，本任务先实现以下字段和关系：

```python
from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.platform.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MembershipRole(str, Enum):
    OWNER = "owner"
    EDITOR = "editor"
    REVIEWER = "reviewer"
    TEACHER = "teacher"


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    license_status: Mapped[str] = mapped_column(String(20), default="pilot")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    daily_ai_quota: Mapped[int] = mapped_column(default=500)
    monthly_budget_cents: Mapped[int] = mapped_column(default=50000)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("organization_id", "user_id", name="uq_membership_user_org"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    organization: Mapped[Organization] = relationship()
    user: Mapped[User] = relationship()


class StaffSession(Base):
    __tablename__ = "staff_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
```

- [ ] **Step 4: 验证模型并通过现有测试**

Run: `python -m pytest tests/platform/test_models.py tests/test_health.py -q`  
Expected: 全部通过。

- [ ] **Step 5: 提交**

```bash
git add app/platform/models.py tests/platform
git commit -m "feat: 增加机构成员与会话模型"
```

### Task 3: 密码、会话、CSRF 与角色依赖

**Files:**
- Create: `app/platform/security.py`
- Create: `app/platform/dependencies.py`
- Create: `tests/platform/test_auth.py`

**Interfaces:**
- `hash_password(password: str) -> str`
- `verify_password(password: str, password_hash: str) -> bool`
- `create_staff_session(session, user_id: str) -> tuple[str, StaffSession]`，返回值第一项是只发送给客户端的原始 Cookie 令牌。
- `get_current_staff(...) -> StaffContext`
- `require_roles(*roles: str)` 返回 FastAPI 依赖。
- `StaffContext` 含 `user`、`membership`、`organization`、`session`。

- [ ] **Step 1: 编写认证失败测试**

在 `tests/platform/test_auth.py` 写：

```python
from app.platform.models import Organization, User
from app.platform.security import hash_password, verify_password


def test_password_is_hashed_and_verified():
    hashed = hash_password("correct horse battery staple")
    assert hashed != "correct horse battery staple"
    assert verify_password("correct horse battery staple", hashed) is True
    assert verify_password("wrong password", hashed) is False


def test_staff_context_requires_membership(db_session):
    from app.platform.dependencies import staff_context_for

    organization = Organization(slug="demo", name="虚拟展馆")
    user = User(email="staff@example.invalid", password_hash=hash_password("safe-password"))
    db_session.add_all([organization, user])
    db_session.commit()
    assert staff_context_for(db_session, user.id, "demo") is None
```

- [ ] **Step 2: 运行并确认失败**

Run: `python -m pytest tests/platform/test_auth.py -q`  
Expected: FAIL，提示认证模块或函数不存在。

- [ ] **Step 3: 实现安全函数**

`security.py` 必须完成：

```python
import hashlib
import secrets
from datetime import timedelta

from pwdlib import PasswordHash
from app.platform.models import StaffSession, utcnow

password_hash = PasswordHash.recommended()

def hash_password(password: str) -> str:
    return password_hash.hash(password)

def verify_password(password: str, encoded: str) -> bool:
    return password_hash.verify(password, encoded)

def create_staff_session(db, user_id: str):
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
```

`dependencies.py` 必须从 Cookie `rca_session` 查未过期会话，再根据路由中的机构 `slug` 查成员关系；不存在时统一返回 404，角色不足返回 403。所有 POST、PUT、PATCH、DELETE 请求读取 `X-CSRF-Token`，与会话令牌不一致时返回 403。

- [ ] **Step 4: 运行认证测试**

Run: `python -m pytest tests/platform/test_auth.py -q`  
Expected: 所有测试通过。

- [ ] **Step 5: 提交**

```bash
git add app/platform/security.py app/platform/dependencies.py tests/platform/test_auth.py
git commit -m "feat: 增加工作人员认证与角色校验"
```

### Task 4: 展项、来源、不可变版本与审核生命周期

**Files:**
- Modify: `app/platform/models.py`
- Create: `app/platform/content_service.py`
- Create: `tests/platform/factories.py`
- Create: `tests/platform/test_content_lifecycle.py`

**Interfaces:**
- Models：`Exhibition`、`Zone`、`Exhibit`、`SourceRecord`、`ContentVersion`、`ReviewAction`、`ConflictGroup`、`AuditLog`。
- `create_exhibit_draft(db, organization_id, zone_id, slug, title, created_by) -> ContentVersion`
- `submit_for_review(db, organization_id, version_id, actor_id) -> ContentVersion`
- `approve_and_publish(db, organization_id, version_id, reviewer_id, comment) -> ContentVersion`
- `withdraw_version(db, organization_id, version_id, actor_id, reason) -> ContentVersion`
- `restore_version_as_draft(db, organization_id, version_id, actor_id) -> ContentVersion`
- `create_revision_from_published(db, organization_id, version_id, actor_id) -> ContentVersion`
- `ContentState`：`draft/pending_review/published/rejected/withdrawn/superseded`。

- [ ] **Step 1: 创建测试工厂并编写生命周期失败测试**

`tests/platform/factories.py` 提供跨任务使用的真实对象工厂：

```python
from types import SimpleNamespace

from app.platform.models import (
    ContentVersion, Exhibit, Exhibition, Membership, MembershipRole,
    Organization, SourceRecord, User, Zone,
)


def seed_org_roles(db, slug="demo", password_hash="hash"):
    org = Organization(slug=slug, name=f"机构 {slug}")
    owner = User(email=f"owner-{slug}@example.invalid", password_hash=password_hash)
    editor = User(email=f"editor-{slug}@example.invalid", password_hash=password_hash)
    reviewer = User(email=f"reviewer-{slug}@example.invalid", password_hash=password_hash)
    db.add_all([org, owner, editor, reviewer])
    db.flush()
    db.add_all([
        Membership(organization_id=org.id, user_id=owner.id, role=MembershipRole.OWNER.value),
        Membership(organization_id=org.id, user_id=editor.id, role=MembershipRole.EDITOR.value),
        Membership(organization_id=org.id, user_id=reviewer.id, role=MembershipRole.REVIEWER.value),
    ])
    exhibition = Exhibition(organization_id=org.id, slug=f"exhibition-{slug}", title="测试展")
    db.add(exhibition)
    db.flush()
    zone = Zone(organization_id=org.id, exhibition_id=exhibition.id, slug=f"zone-{slug}", title="测试展区")
    db.add(zone)
    db.flush()
    exhibit = Exhibit(organization_id=org.id, zone_id=zone.id, slug=f"exhibit-{slug}", title="测试展项")
    db.add(exhibit)
    db.commit()
    return SimpleNamespace(
        org=org, owner=owner, editor=editor, reviewer=reviewer,
        exhibition=exhibition, zone=zone, exhibit=exhibit,
    )


def add_valid_source(db, organization_id):
    source = SourceRecord(
        organization_id=organization_id,
        title="公开科普资料", publisher="公开机构",
        url="https://example.invalid/source",
        published_on="2026-01-01", accessed_on="2026-12-26",
        rights_basis="项目自行概括公开资料，未收录原文",
        review_state="approved",
    )
    db.add(source)
    db.flush()
    return source


def create_draft_with_valid_source(db, fixture, created_by=None):
    body = {
        mode: {"title": "讲解", "body": f"{mode} 讲解正文", "suggested_questions": ["这是什么？"]}
        for mode in ("public", "student", "advanced", "teacher")
    }
    version = ContentVersion(
        organization_id=fixture.org.id, exhibit_id=fixture.exhibit.id,
        version_number=1, state="draft", body_json=body,
        contains_ai_draft=False, created_by=created_by or fixture.editor.id,
    )
    version.sources.append(add_valid_source(db, fixture.org.id))
    db.add(version)
    db.commit()
    return version
```

同一工厂文件继续提供以下组合函数：

```python
from app.platform.content_service import (
    approve_and_publish, submit_for_review,
)


def publish_valid_version(db, fixture):
    version = create_draft_with_valid_source(db, fixture)
    submit_for_review(db, fixture.org.id, version.id, fixture.editor.id)
    return approve_and_publish(
        db, fixture.org.id, version.id, fixture.reviewer.id, "测试通过"
    )


def create_pending_version_with_source(db, fixture, rights_basis):
    version = create_draft_with_valid_source(db, fixture)
    version.sources[0].rights_basis = rights_basis
    db.commit()
    return submit_for_review(db, fixture.org.id, version.id, fixture.editor.id)


def seed_two_orgs_with_version(db):
    a = seed_org_roles(db, slug="org-a")
    b = seed_org_roles(db, slug="org-b")
    version = publish_valid_version(db, a)
    return a, b, version
```

创建 `tests/platform/test_content_lifecycle.py`：

```python
def test_editor_cannot_approve_own_version(db_session):
    fixture = seed_org_roles(db_session)
    version = create_draft_with_valid_source(db_session, fixture, fixture.editor.id)
    submit_for_review(db_session, fixture.org.id, version.id, fixture.editor.id)

    with pytest.raises(ReviewSeparationError):
        approve_and_publish(db_session, fixture.org.id, version.id, fixture.editor.id, "ok")


def test_published_version_is_immutable_and_edit_creates_new_draft(db_session):
    fixture = seed_org_roles(db_session)
    published = publish_valid_version(db_session, fixture)
    draft = create_revision_from_published(db_session, fixture.org.id, published.id, fixture.editor.id)
    draft.body_json = {"public": "新版本"}
    db_session.commit()

    db_session.refresh(published)
    assert published.body_json["public"] != "新版本"
    assert draft.version_number == published.version_number + 1
```

- [ ] **Step 2: 运行并确认失败**

Run: `python -m pytest tests/platform/test_content_lifecycle.py -q`  
Expected: FAIL，提示版本模型或服务不存在。

- [ ] **Step 3: 增加内容模型**

`ContentVersion` 至少含：

```text
id, organization_id, exhibit_id, version_number, state,
body_json, contains_ai_draft, created_by, submitted_by,
reviewed_by, review_comment, created_at, submitted_at,
reviewed_at, published_at, withdrawn_at, withdrawn_reason
```

`body_json` 固定保存四项：`public`、`student`、`advanced`、`teacher`，每项包含 `title`、`body` 和 `suggested_questions`。`SourceRecord` 保存标题、发布机构、URL、发布日期、访问日期、权利依据和审核状态；被版本引用后不可更新，修订必须创建新来源记录。

`Exhibit` 保存 `published_version_id`、`latest_version_id` 和 `conflict_group_id`。`ReviewAction` 保存动作、操作人、时间、意见、前后版本和差异摘要；`AuditLog` 保存机构、操作人、实体、动作和最小必要元数据。

- [ ] **Step 4: 实现状态机**

`content_service.py` 使用单事务完成每次状态变更：

```python
class ReviewSeparationError(ValueError):
    pass


def approve_and_publish(db, organization_id, version_id, reviewer_id, comment):
    version = get_version_for_org(db, organization_id, version_id)
    assert_role(db, organization_id, reviewer_id, {"reviewer", "owner"})
    if version.state != "pending_review":
        raise InvalidTransition("只有待审核版本可以发布")
    if version.submitted_by == reviewer_id:
        raise ReviewSeparationError("提交版本的人不能批准该版本")
    validate_sources_ready(db, version)
    version.state = "published"
    version.reviewed_by = reviewer_id
    version.review_comment = comment
    version.reviewed_at = utcnow()
    version.published_at = utcnow()
    exhibit = db.get(Exhibit, version.exhibit_id)
    if exhibit.published_version_id:
        previous = db.get(ContentVersion, exhibit.published_version_id)
        previous.state = "superseded"
    exhibit.published_version_id = version.id
    db.add(ReviewAction.from_version(version, reviewer_id, "publish", comment))
    db.commit()
    return version
```

`withdraw_version` 只能撤回当前发布版本，保留正文和历史记录并清空 `published_version_id`。`restore_version_as_draft` 只复制旧版本内容生成新草稿，不能把旧状态直接改回发布。

- [ ] **Step 5: 验证、回归并提交**

Run: `python -m pytest tests/platform/test_content_lifecycle.py -q`  
Run: `python -m pytest tests -q`  
Expected: 新测试和原有测试全部通过。

```bash
git add app/platform tests/platform/test_content_lifecycle.py
git commit -m "feat: 实现内容版本和审核状态机"
```

### Task 5: 数据库迁移与机构隔离查询

**Files:**
- Create: `alembic.ini`
- Create: `migrations/env.py`
- Create: `migrations/versions/20261226_0001_platform_foundation.py`
- Create: `tests/platform/test_migrations.py`
- Create: `tests/platform/test_organization_isolation.py`

**Interfaces:**
- `get_version_for_org(db, organization_id, version_id) -> ContentVersion`
- `get_source_for_org(db, organization_id, source_id) -> SourceRecord`
- 不匹配机构时统一抛出 `ResourceNotFound`。

- [ ] **Step 1: 编写跨机构失败测试**

```python
def test_org_b_cannot_read_org_a_version(db_session):
    a, b, version = seed_two_orgs_with_version(db_session)
    with pytest.raises(ResourceNotFound):
        get_version_for_org(db_session, b.id, version.id)


def test_org_b_cannot_withdraw_org_a_version(db_session):
    a, b, version = seed_two_orgs_with_version(db_session)
    with pytest.raises(ResourceNotFound):
        withdraw_version(db_session, b.id, version.id, b.owner_id, "越权")
```

- [ ] **Step 2: 运行并确认失败**

Run: `python -m pytest tests/platform/test_organization_isolation.py -q`  
Expected: FAIL，提示隔离查询函数不存在。

- [ ] **Step 3: 配置 Alembic 并生成首个迁移**

`migrations/env.py` 从 `app.platform.db.Base.metadata` 获取模型并通过 `DATABASE_URL` 创建连接。迁移 `20261226_0001_platform_foundation.py` 创建 Task 2 和 Task 4 的全部表与唯一约束，不写入演示数据。

Run: `python -m alembic upgrade head`  
Expected: 本地数据库成功升级。

- [ ] **Step 4: 实现机构限制查询**

所有服务查询采用以下形式，禁止先按主键查询后再由 Python 判断机构：

```python
def get_version_for_org(db, organization_id: str, version_id: str) -> ContentVersion:
    version = db.query(ContentVersion).filter_by(
        id=version_id,
        organization_id=organization_id,
    ).one_or_none()
    if version is None:
        raise ResourceNotFound("内容版本不存在")
    return version
```

- [ ] **Step 5: 验证并提交**

Run: `python -m pytest tests/platform/test_organization_isolation.py tests/platform/test_migrations.py -q`  
Expected: 全部通过。

```bash
git add alembic.ini migrations app/platform/content_service.py tests/platform
git commit -m "feat: 增加数据库迁移与机构隔离查询"
```

### Task 6: 来源权利校验与审核员冲突标记

**Files:**
- Modify: `app/platform/models.py`
- Modify: `app/platform/content_service.py`
- Create: `tests/platform/test_source_rights.py`

**Interfaces:**
- `SourceReadinessError`：来源不满足发布条件。
- `mark_conflicting_sources(db, organization_id, source_ids, reviewer_id, scope_note) -> ConflictGroup`
- 发布前 `validate_sources_ready` 必须验证：标题、发布机构、`http/https` URL、发布日期、访问日期、`rights_basis` 均非空。

- [ ] **Step 1: 编写失败测试**

```python
def test_source_without_rights_basis_blocks_publication(db_session):
    fixture = seed_org_roles(db_session)
    version = create_pending_version_with_source(db_session, fixture, rights_basis="")
    with pytest.raises(SourceReadinessError):
        approve_and_publish(db_session, fixture.org.id, version.id, fixture.reviewer.id, "通过")


def test_reviewer_can_mark_two_sources_as_conflicting(db_session):
    fixture = seed_org_roles(db_session)
    source_a = add_valid_source(db_session, fixture.org.id)
    source_b = add_valid_source(db_session, fixture.org.id)
    group = mark_conflicting_sources(
        db_session,
        fixture.org.id,
        [source_a.id, source_b.id],
        fixture.reviewer.id,
        "分别适用于 2024 与 2026 年车型",
    )
    assert set(group.source_ids) == {source_a.id, source_b.id}
```

- [ ] **Step 2: 运行并确认失败**

Run: `python -m pytest tests/platform/test_source_rights.py -q`  
Expected: FAIL，提示来源校验或冲突标记不存在。

- [ ] **Step 3: 实现来源校验**

合法 URL 只允许 `http://` 或 `https://`。权利依据必须是审核员可读的明确文本，例如“项目自行概括公开官方资料，未收录原文”“机构原创讲解稿”“已取得图片使用授权”。空值、`未知` 或单字符占位内容全部拒绝。

- [ ] **Step 4: 实现冲突组与审计**

冲突组必须引用同一机构且审核状态有效的两个以上来源，记录审核员、范围说明和时间。冲突组修改创建审计日志；访客端如何同时展示双方说法在计划 2 实现。

- [ ] **Step 5: 验证并提交**

Run: `python -m pytest tests/platform/test_source_rights.py tests/platform/test_content_lifecycle.py -q`  
Expected: 全部通过。

```bash
git add app/platform tests/platform/test_source_rights.py
git commit -m "feat: 增加来源权利与冲突组校验"
```

### Task 7: 工作人员管理 API

**Files:**
- Create: `app/platform/schemas.py`
- Create: `app/platform/admin_router.py`
- Modify: `app/main.py`
- Create: `tests/platform/test_admin_api.py`

**Interfaces:**
- `POST /api/staff/auth/login`
- `POST /api/staff/auth/logout`
- `GET /api/staff/auth/me`
- `GET /api/staff/orgs/{slug}/exhibitions`
- `POST /api/staff/orgs/{slug}/exhibits`
- `PUT /api/staff/orgs/{slug}/versions/{version_id}`
- `POST /api/staff/orgs/{slug}/versions/{version_id}/submit`
- `POST /api/staff/orgs/{slug}/versions/{version_id}/approve`
- `POST /api/staff/orgs/{slug}/versions/{version_id}/withdraw`
- `POST /api/staff/orgs/{slug}/versions/{version_id}/restore`

- [ ] **Step 1: 编写 API 失败测试**

测试至少覆盖：

```python
def test_editor_cannot_call_approve_endpoint(api_client, seeded_org):
    login(api_client, seeded_org.editor_email, seeded_org.password)
    version = create_pending_version(seeded_org)
    response = api_client.post(
        f"/api/staff/orgs/{seeded_org.slug}/versions/{version.id}/approve",
        headers=csrf_headers(api_client),
        json={"comment": "越权通过"},
    )
    assert response.status_code == 403


def test_org_b_route_cannot_return_org_a_resource(api_client, seeded_two_orgs):
    login(api_client, seeded_two_orgs.b_owner_email, seeded_two_orgs.password)
    response = api_client.get(
        f"/api/staff/orgs/{seeded_two_orgs.org_b.slug}/exhibitions"
    )
    assert seeded_two_orgs.org_a_exhibition_id not in response.text
```

- [ ] **Step 2: 运行并确认失败**

Run: `python -m pytest tests/platform/test_admin_api.py -q`  
Expected: 404 或模块不存在。

- [ ] **Step 3: 实现登录和 Cookie**

登录成功设置 `rca_session` Cookie，响应正文返回当前用户、角色列表和 `csrf_token`。生产环境根据 `APP_ENV=production` 启用 `Secure`。登出删除当前会话和 Cookie。错误统一为“邮箱或密码不正确”，不区分账号是否存在。

- [ ] **Step 4: 实现管理路由**

所有机构路由通过 `get_current_staff` 和 `require_roles` 获取机构，不接收客户端提交的 `organization_id` 作为授权依据。版本更新只允许草稿状态；提交由 `editor` 或 `owner`；发布由 `reviewer` 或 `owner` 且执行双人检查；撤回由 `reviewer` 或 `owner`；教师只能读取已发布内容。

- [ ] **Step 5: 验证并提交**

Run: `python -m pytest tests/platform/test_admin_api.py -q`  
Run: `python -m pytest tests -q`  
Expected: 新旧测试全部通过。

```bash
git add app/platform app/main.py tests/platform/test_admin_api.py
git commit -m "feat: 增加机构内容管理 API"
```

### Task 8: 工作人员初始化命令与管理工作区

**Files:**
- Create: `app/platform/cli.py`
- Create: `public/admin.html`
- Create: `public/admin.css`
- Create: `public/admin.js`
- Modify: `app/main.py`
- Create: `tests/platform/test_admin_frontend.py`
- Create: `docs/exhibition-admin-runbook.md`

**Interfaces:**
- CLI：`create-org`、`create-staff`、`assign-role`。
- 页面：`/admin`。
- 管理页面只调用 `/api/staff/*`，不包含 DeepSeek 密钥。

- [ ] **Step 1: 编写页面契约失败测试**

```python
def test_admin_page_has_login_and_review_regions(client):
    page = client.get("/admin")
    assert page.status_code == 200
    assert 'id="staff-login-form"' in page.text
    assert 'id="content-versions"' in page.text
    assert "DeepSeek" not in client.get("/admin.js").text
```

- [ ] **Step 2: 运行并确认失败**

Run: `python -m pytest tests/platform/test_admin_frontend.py -q`  
Expected: `/admin` 返回 404。

- [ ] **Step 3: 实现管理员 CLI**

命令通过 `getpass` 读取密码，不把密码放在命令行参数。`create-org` 创建机构并设置 `pilot` 状态、每日额度和月度预算。`create-staff` 创建用户并用 Argon2 保存密码。`assign-role` 添加或更新成员角色。重复邮箱或机构 slug 返回非零退出码。

- [ ] **Step 4: 实现原生管理页面**

页面包含登录、当前机构选择、展项列表、四模式文本框、推荐问题、来源列表、提交审核、审核通过、撤回和恢复按钮。所有内容通过 `textContent` 写入，不使用模型返回的 HTML。API 请求从登录响应保存 CSRF 令牌并放在 `X-CSRF-Token` 请求头。

- [ ] **Step 5: 编写操作手册并验证**

`docs/exhibition-admin-runbook.md` 写明：

```text
python -m alembic upgrade head
python -m app.platform.cli create-org --slug hunan-demo --name "湖南铁路装备科普虚拟展"
python -m app.platform.cli create-staff --email editor@example.invalid
python -m app.platform.cli assign-role --email editor@example.invalid --org hunan-demo --role editor
```

手册继续列出审核员创建、撤回理由、恢复为新草稿和备份数据库的完整步骤。

Run: `python -m pytest tests/platform/test_admin_frontend.py -q`  
Run: `node --check public/admin.js`  
Expected: 全部通过。

- [ ] **Step 6: 提交**

```bash
git add app/platform/cli.py public/admin* app/main.py tests/platform docs/exhibition-admin-runbook.md
git commit -m "feat: 增加工作人员初始化与审核工作区"
```

### Task 9: 计划验收与端到端回归

**Files:**
- Create: `tests/platform/test_tenant_content_e2e.py`
- Modify: `.github/workflows/tests.yml`

**Interfaces:**
- 消耗前面全部公开接口，不新增生产接口。

- [ ] **Step 1: 编写完整工作流测试**

测试使用两个机构、每机构 owner/editor/reviewer，完成：编辑创建来源和草稿 → 提交 → 编辑尝试自批失败 → reviewer 发布 → 访客读取公开版本尚由后续计划实现，本计划先验证管理员读取 → 创建修订 → 旧版本保持不变 → 撤回且历史仍在 → 恢复为新草稿 → 机构 B 所有越权请求失败。

- [ ] **Step 2: 运行并修正缺口**

Run: `python -m pytest tests/platform/test_tenant_content_e2e.py -q`  
Expected: PASS。如发现业务服务不能完成流程，修改服务而不是放宽测试。

- [ ] **Step 3: 更新 CI**

在现有 GitHub Actions 的 Python 检查前加入：

```yaml
- name: 数据库迁移检查
  run: |
    DATABASE_URL=sqlite+pysqlite:///./ci-platform.db python -m alembic upgrade head
```

现有 `python -m pytest tests -q` 会自动运行 `tests/platform`。

- [ ] **Step 4: 完整验证**

Run: `python -m pytest tests -q`  
Run: `python -m compileall -q app tests`  
Run: `node --check public/app.js`  
Run: `node --check public/storage.js`  
Run: `node --check public/admin.js`  
Expected: 原铁路小课堂、招聘专业库和全部平台治理测试通过。

- [ ] **Step 5: 提交并进入计划 2**

```bash
git add tests/platform .github/workflows/tests.yml
git commit -m "test: 验收机构隔离与内容审核流程"
```

完成本计划后再编写并执行“计划 2：访客扫码讲解与安全问答”。不要把访客接口和支付提前混入本计划。

