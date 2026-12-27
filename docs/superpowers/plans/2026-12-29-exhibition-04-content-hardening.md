# 展馆 AI 讲解助手计划 4：正式内容、隐私与试点硬化 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不改动机构隔离、审核和问答边界的前提下，补齐 4 个展区 12 个正式展项、完整隐私说明、备份恢复与预算演练工具、商业试点材料和 V1 验收。

**Architecture:** 把正式内容保存为可审查的 JSON 内容包，由独立验证器检查结构，再由幂等导入器通过现有编辑—审核服务创建草稿、提交审核并按显式确认发布。隐私说明使用静态页面并由 Service Worker 缓存；备份恢复和预算熔断使用可测试的运维模块；试点与事故处理写入运行手册。

**Tech Stack:** FastAPI、SQLAlchemy、Alembic、原生 HTML/CSS/JavaScript、Service Worker、SQLite、PostgreSQL、pytest、Node 行为测试。

**Spec:** `docs/superpowers/specs/2026-12-26-exhibition-ai-v1-design.md`

## Global Constraints

- 公开内容只能来自公开或有权使用的资料，正文为项目自行概括，不复制受版权保护的完整文本。
- AI 生成或 AI 辅助整理的内容必须以待审核草稿进入系统；只有不同账号的审核员显式确认后才能发布。
- 不收集访客姓名、手机号、学校、班级、学生答案或成绩；不保存原始 IP。
- 未反馈回答快照保留 24 小时，反馈快照保留 90 天，聚合统计长期保留。
- 公开页面只缓存已审核文字、任务单和版本；不缓存模型回答、反馈、工作人员接口或密钥。
- 不连接 12306，不处理实时余票、列车位置、内部调度、员工数据或未授权铁路资料。
- 不新增数据库迁移，不修改计划 1—3 的不可变版本、审核分离和机构隔离规则。
- 新功能先写失败测试，再写最小实现；完成后运行全量 pytest、Node 行为测试和 Alembic 检查。

## File Structure

- `data/exhibition_v1/sources.json`：计划 4 公共来源与权利说明。
- `data/exhibition_v1/exhibits.json`：4 个展区、12 个展项、四种模式和推荐问题。
- `app/platform/v1_content.py`：加载和验证内容包，定义数据类与错误类型。
- `app/platform/v1_seeding.py`：幂等创建来源、展区、草稿、提交审核、显式发布和 V1 验收统计。
- `app/platform/v1_cli.py`：验证、导入、发布确认和验收命令。
- `public/privacy.html`、`public/privacy.css`：完整公开隐私说明。
- `app/platform/db_backup.py`：SQLite 备份、完整性验证和确认式恢复。
- `app/platform/drills.py`：机构月度额度和平台月度硬上限熔断演练。
- `app/platform/ops_cli.py`：备份、验证、恢复与预算演练命令。
- `docs/exhibition-operations-hardening.md`：数据地图、备份恢复、部署回滚、预算与事故处理。
- `docs/exhibition-pilot-kit.md`：4 周试点、内容授权、合同边界、评估表和 V1 验收。
- `tests/platform/test_v1_content.py`、`test_v1_seeding.py`、`test_privacy_page.py`、`test_db_backup.py`、`test_drills.py`、`test_plan4_docs.py`、`test_v1_e2e.py`。

### Task 1: 正式内容包与静态验证

**Files:**
- Create: `data/exhibition_v1/sources.json`
- Create: `data/exhibition_v1/exhibits.json`
- Create: `app/platform/v1_content.py`
- Test: `tests/platform/test_v1_content.py`

**Interfaces:**
- `V1ContentError(ValueError)`：内容包结构或来源错误。
- `V1Source(id, title, publisher, url, published_on, accessed_on, rights_basis)`。
- `V1Mode(title, body, suggested_questions)`。
- `V1Exhibit(slug, zone_slug, title, source_ids, modes, contains_ai_draft=True)`。
- `V1ContentPackage(slug, title, zones, exhibits, sources)`。
- `load_v1_content(root: Path = Path("data/exhibition_v1")) -> V1ContentPackage`。
- `validate_v1_content(package: V1ContentPackage) -> None`。

展区与展项固定为：

| 展区 | 展项 slug |
|---|---|
| 机车动力 | `traction-basics`、`pantograph-traction`、`locomotive-evolution` |
| 动车组与关键部件 | `emu-distributed-power`、`bogie-stability`、`braking-and-monitoring` |
| 轨道与制造质量 | `track-components`、`welded-rail`、`rail-manufacturing-quality` |
| 安全与未来 | `platform-electrification-safety`、`signaling-interlocking`、`green-new-power` |

- [ ] **Step 1: 写失败测试**

测试内容包恰好有 4 个展区、12 个展项，每个展项有 `public`、`student`、`advanced`、`teacher` 四个非空模式，每模式至少 2 个推荐问题，每展项至少 1 个有效来源；来源 URL 必须为 http/https，权利依据不能是“未知”或空。再测试重复 slug、缺失模式和未知来源会抛出 `V1ContentError`。

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/platform/test_v1_content.py -v`

Expected: FAIL，提示 `app.platform.v1_content` 或数据文件不存在。

- [ ] **Step 3: 编写来源和 12 个展项内容**

来源覆盖现有 S1—S11，并增加转向架、制动、氢能动力、数字化制造和国家铁路局检验检测规则。每项四种模式只改变语言深度和任务方式，不改变事实。所有展项保持 `contains_ai_draft: true`。

- [ ] **Step 4: 实现数据类和验证器**

加载 JSON 时使用 `utf-8`；验证失败统一抛出 `V1ContentError`，错误信息包含展项 slug 和字段名。

- [ ] **Step 5: 运行测试确认通过并提交**

Run: `pytest tests/platform/test_v1_content.py -v`

```powershell
git add data/exhibition_v1 app/platform/v1_content.py tests/platform/test_v1_content.py
git commit -m "feat: 增加计划4正式展项内容包与验证"
```

### Task 2: 幂等导入、审核确认与 V1 验收

**Files:**
- Create: `app/platform/v1_seeding.py`
- Create: `app/platform/v1_cli.py`
- Test: `tests/platform/test_v1_seeding.py`

**Interfaces:**
- `SeedResult(created_sources, reused_sources, created_zones, created_exhibits, submitted_versions, published_versions, skipped_existing)`。
- `seed_v1_content(db, package, *, org_slug, editor_email, reviewer_email=None, publish=False, confirm_reviewed=False) -> SeedResult`。
- `V1AcceptanceReport(ready, zone_count, published_exhibits, missing_exhibits, incomplete_modes, missing_sources)`。
- `inspect_v1_acceptance(db, org_slug, package=load_v1_content()) -> V1AcceptanceReport`。

- [ ] **Step 1: 写失败测试**

测试：(1) 首次导入创建 4 个展区、12 个待审核草稿；(2) 重复运行不重复来源、展项或版本；(3) `publish=True` 但没有 `reviewer_email` 或 `confirm_reviewed=True` 时拒绝；(4) 编辑和审核为同一用户时拒绝；(5) 显式确认后 12 个展项均发布且 `inspect_v1_acceptance().ready is True`；(6) 已有已发布 `traction-basics` 时保留原版本并跳过。

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/platform/test_v1_seeding.py -v`

Expected: FAIL，导入模块不存在。

- [ ] **Step 3: 实现幂等导入与验收**

按机构区分来源 URL；按展区标题匹配现有展区；按 slug 匹配展项。新展项调用 `create_exhibit_draft`，写入 `body_json` 和 `contains_ai_draft=True`，绑定来源并写 `edit_draft` 审计，再调用 `submit_for_review`。显式发布调用 `approve_and_publish`，审核意见固定为“计划4内容包经人工确认后发布”。任何已有 slug 不改写历史版本。

- [ ] **Step 4: 增加命令行**

`python -m app.platform.v1_cli validate --root data/exhibition_v1` 输出四区十二项统计。

`python -m app.platform.v1_cli seed --org hunan-demo --editor-email editor@hunan-demo.local --reviewer-email owner@hunan-demo.local --confirm-reviewed --publish` 导入并显式发布。

`python -m app.platform.v1_cli acceptance --org hunan-demo` 输出 JSON；未达到 12 个完整发布展项时退出码为 1。

- [ ] **Step 5: 运行测试并提交**

Run: `pytest tests/platform/test_v1_seeding.py -v`

```powershell
git add app/platform/v1_seeding.py app/platform/v1_cli.py tests/platform/test_v1_seeding.py
git commit -m "feat: 增加正式内容幂等导入与V1验收"
```

### Task 3: 完整隐私说明页

**Files:**
- Create: `public/privacy.html`
- Create: `public/privacy.css`
- Modify: `app/platform/public_router.py`
- Modify: `public/exhibit.html`、`public/task.html`、`public/index.html`
- Modify: `public/offline-cache.js`
- Test: `tests/platform/test_privacy_page.py`

**Interfaces:**
- `GET /privacy`、`GET /privacy.html` 返回静态隐私页面；`GET /privacy.css` 返回样式。
- `OfflineCache.shellForPath("/privacy") == "/privacy.html"`；`PRECACHE_URLS` 包含隐私页和样式。

- [ ] **Step 1: 写失败测试**

测试页面返回 200，并包含以下主题：免注册、不收集姓名手机号学校班级、学生答案与成绩、匿名统计、24 小时回答快照、90 天反馈、聚合统计、Cookie、IndexedDB 与 Service Worker、模型接收的问题和已审核片段、第三方模型训练与地域条款、DeepSeek 开放平台隐私政策链接、不用于广告、异常数据处理、GitHub Issue 联系入口。测试首页、展项页和任务页均链接 `/privacy`。

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/platform/test_privacy_page.py -v`

Expected: FAIL，`/privacy` 返回 404。

- [ ] **Step 3: 编写静态隐私页面和样式**

页面不得包含追踪脚本、广告或表单。明确当前公共演示环境部署在 Render，使用兼容 OpenAI 的第三方模型服务，公共部署当前可能使用 DeepSeek API；正式机构部署的模型、地域、留存和训练条款由合同披露，运营方切换服务商时必须同步更新说明。

- [ ] **Step 4: 接入路由、页面链接和缓存**

缓存版本改为 `20261229-1`；加入 `/privacy.html`、`/privacy.css`，并让 `/privacy` 导航离线回退到 `/privacy.html`。

- [ ] **Step 5: 运行测试并提交**

Run: `pytest tests/platform/test_privacy_page.py tests/platform/test_offline_cache_behavior.py -v`

```powershell
git add public app/platform/public_router.py tests/platform/test_privacy_page.py
git commit -m "feat: 增加完整隐私说明与离线访问"
```

### Task 4: SQLite 备份、验证和恢复

**Files:**
- Create: `app/platform/db_backup.py`
- Test: `tests/platform/test_db_backup.py`

**Interfaces:**
- `BackupError(RuntimeError)`。
- `backup_sqlite(source: Path, output: Path) -> BackupInfo`。
- `verify_sqlite_backup(path: Path) -> BackupInfo`。
- `restore_sqlite(backup: Path, target: Path, *, confirm: bool) -> BackupInfo`。

- [ ] **Step 1: 写失败测试**

用临时 SQLite 数据库插入一条机构和一条展项记录，备份后用 `PRAGMA integrity_check` 返回 `ok`；修改原库后，只有 `confirm=True` 才能恢复并还原原记录；`confirm=False`、损坏文件、缺少核心表的文件均拒绝。

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/platform/test_db_backup.py -v`

Expected: FAIL，模块不存在。

- [ ] **Step 3: 实现备份与确认式恢复**

使用 SQLite backup API 生成临时文件，验证 `organizations`、`users`、`content_versions` 等核心表存在后再原子替换目标；恢复不得接受未经确认的调用。

- [ ] **Step 4: 运行测试并提交**

Run: `pytest tests/platform/test_db_backup.py -v`

```powershell
git add app/platform/db_backup.py tests/platform/test_db_backup.py
git commit -m "feat: 增加SQLite备份校验与确认式恢复"
```

### Task 5: 预算熔断演练与运维命令

**Files:**
- Create: `app/platform/drills.py`
- Create: `app/platform/ops_cli.py`
- Test: `tests/platform/test_drills.py`

**Interfaces:**
- `BudgetDrillResult(organization_cap_blocked, platform_cap_blocked, first_reservation_succeeded)`。
- `run_budget_drill(now: datetime | None = None) -> BudgetDrillResult`。

- [ ] **Step 1: 写失败测试**

机构月度预算只允许一次调用时，第一次 `reserve_ai_call` 返回预留，第二次返回 `None`。平台硬上限只允许一次调用时，甲机构第一次成功，乙机构第一次被平台硬上限阻止。

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/platform/test_drills.py -v`

Expected: FAIL，模块不存在。

- [ ] **Step 3: 实现临时数据库演练**

演练只使用内存 SQLite；不得连接 `SessionLocal`、生产数据库或模型 API。使用 `unittest.mock.patch.dict` 临时设置 `PLATFORM_MONTHLY_BUDGET_CENTS`，结束后恢复环境。

- [ ] **Step 4: 实现运维 CLI**

`python -m app.platform.ops_cli backup-sqlite --source data/platform.db --output backups/platform.sqlite3`。

`python -m app.platform.ops_cli verify-backup --path backups/platform.sqlite3`。

`python -m app.platform.ops_cli restore-sqlite --backup backups/platform.sqlite3 --target data/platform.db --confirm`。

`python -m app.platform.ops_cli budget-drill`。

- [ ] **Step 5: 运行测试并提交**

Run: `pytest tests/platform/test_drills.py -v`

```powershell
git add app/platform/drills.py app/platform/ops_cli.py tests/platform/test_drills.py
git commit -m "feat: 增加预算熔断与备份恢复命令"
```

### Task 6: 试点手册、数据地图与 V1 验收文档

**Files:**
- Create: `docs/exhibition-operations-hardening.md`
- Create: `docs/exhibition-pilot-kit.md`
- Modify: `docs/exhibition-admin-runbook.md`
- Modify: `README.md`
- Test: `tests/platform/test_plan4_docs.py`

**Interfaces:**
- 运维文档覆盖隐私数据地图、Render PostgreSQL 备份、恢复前验证、部署回滚、预算熔断、保存期限清理、监控和事故处理。
- 试点手册覆盖 4 周交付、来源权利表、模型数据条款、机构合同边界、匿名指标、试点验收和 20 万元预算使用。

- [ ] **Step 1: 写文档契约测试**

测试文档存在并包含关键段落：Render PostgreSQL、`pg_dump`、隔离库恢复、应用回滚不等于数据库回滚、预算熔断、DeepSeek 书面条款、4 周试点、只读任务不收集学生答案、3 个试点中至少 2 个继续或付费、隐私页、V1 验收命令。

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/platform/test_plan4_docs.py -v`

Expected: FAIL，文档不存在。

- [ ] **Step 3: 编写运维与试点文档**

PostgreSQL 备份使用 `pg_dump --format=custom`，恢复先在隔离数据库执行 `pg_restore` 并运行 `alembic current`、核心表计数和公开接口冒烟；验证后按变更窗口切换。Render 页面回滚只回滚应用版本，不回滚数据库。

- [ ] **Step 4: 更新 README 与运行手册**

增加 `/privacy`、正式内容包命令、验收命令、备份恢复命令和“计划 4 已完成/仍需现场试点”边界。

- [ ] **Step 5: 运行测试并提交**

Run: `pytest tests/platform/test_plan4_docs.py -v`

```powershell
git add docs README.md tests/platform/test_plan4_docs.py
git commit -m "docs: 完成展馆运维硬化与试点手册"
```

### Task 7: 端到端验收与全量验证

**Files:**
- Create: `tests/platform/test_v1_e2e.py`

**Interfaces:**
- 使用真实 SQLite 表、现有内容服务、12 项内容包和两个不同账号完成编辑提交、审核发布、读取公开版本和验收检查。

- [ ] **Step 1: 写失败测试**

测试经用户确认的导入生成 4 个展区、12 个已发布展项；每个展项公开读取均有 4 模式、至少 2 个推荐问题和来源；重复导入不新增版本；验收报告 `ready=True`；公开页面路由包含计划 4 展项；隐私页和内容包的来源链接可达于静态契约测试。

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/platform/test_v1_e2e.py -v`

Expected: FAIL，端到端测试尚未接通。

- [ ] **Step 3: 实现测试固定装置并修复实现问题**

使用临时 SQLite 文件，创建机构、owner、editor、reviewer 和角色；测试结束后关闭引擎。

- [ ] **Step 4: 运行全量验证**

Run: `pytest tests -q`

Run: `python -m alembic upgrade head`（使用临时 SQLite URL）并检查 `python -m alembic downgrade 20261228_0009` 后重新升级。

Run: `node tests/platform/test_offline_cache_behavior.py` 所覆盖的行为测试由 pytest 调用的 Node 脚本执行。

Run: `python -m app.platform.v1_cli validate --root data/exhibition_v1`。

Run: `python -m app.platform.ops_cli budget-drill`。

- [ ] **Step 5: 提交验收**

```powershell
git add tests/platform/test_v1_e2e.py
git commit -m "test: 验收计划4正式内容、隐私与运维硬化"
```

## 完成门槛

- 4 个展区、12 个展项的内容包验证通过，每个展项具有四模式和有效来源。
- 导入默认停留在待审核；只有不同账号显式确认后才发布，重复导入不产生重复版本。
- `/privacy` 可访问，首页、展项页和任务页均链接完整隐私说明。
- SQLite 备份恢复测试通过；PostgreSQL 隔离库恢复和 Render 应用回滚步骤写入手册。
- 机构月度预算和平台硬上限熔断演练通过，检索和已发布内容不受预算熔断影响。
- 全量 pytest、Alembic 和 Node 行为测试通过。
- 现场三个湖南试点仍需真实机构参与，不把测试或演示当作商业试点结果。
