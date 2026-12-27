# 展馆 AI 讲解助手计划 3：教师任务、匿名统计与弱网缓存 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不收集学生个人答案的前提下，提供教师研学任务单、基础匿名统计和比计划 2 更完整的弱网阅读体验。

**Architecture:** 在现有机构隔离、已发布版本和匿名统计基础上增加任务单版本/活动码、教师管理 API 和公开只读任务页面。统计只扩展聚合计数，不保存身份。浏览器缓存使用显式版本清单与 Service Worker，离线仅阅读已审核文字，模型问答必须联网。

**Tech Stack:** FastAPI、SQLAlchemy/Alembic、原生 HTML/CSS/JavaScript、Service Worker/Cache Storage、pytest、Node 行为测试。

**Spec:** `docs/superpowers/specs/2026-12-26-exhibition-ai-v1-design.md`

## Global Constraints

- 不收集学生姓名、账号、答案、成绩；不显示“完成率”。
- 任务单只能引用本机构当前已发布展项版本；撤回后公开任务页必须立即不可用并清除缓存。
- 活动码是随机公开标识，不是身份认证；可设置有效期。
- 统计只保存机构和日期聚合值及内容版本状态，不写入原始 IP、邮箱或学生信息。
- 弱网缓存只缓存已审核文字/来源摘要/任务单和版本号；不缓存密钥，不执行离线模型问答。
- 所有任务单创建/修改/撤回记录机构和操作人；教师只能管理本机构任务单。
- 不修改历史迁移，新增迁移编号从 `20261228_0008` 开始。
- 保留计划 1/2 和现有铁路小课堂全部测试。

## File Structure

- `app/platform/task_models.py`：TaskSheet、TaskSheetItem、TaskSheetVersion 和匿名打开事件聚合。
- `app/platform/task_service.py`：创建、修订、发布、撤回、活动码和公开只读查询。
- `app/platform/task_schemas.py`、`task_router.py`：教师与公开任务 API。
- `app/platform/stats_service.py`、`stats_router.py`：匿名聚合统计和管理查询。
- `public/tasks.js`、`task.html`、`task.css`：公开任务单页面。
- `public/admin.js`、`admin.html`：教师任务单和统计入口。
- `public/sw.js`、`manifest.webmanifest`：基础弱网缓存。
- `tests/platform/test_tasks_*.py`、`test_stats_*.py`、`test_offline_*.py`。

### Task 1: 任务单模型、版本与迁移

- [ ] 写失败测试并实现 `TaskSheet`、`TaskSheetItem`、`TaskSheetVersion`、`TaskOpenCounter`；任务单引用固定已发布 `content_version_id`，不能随展项后续更新漂移。
- [ ] 活动码随机且唯一，支持 expires_at；内容包含标题、说明、适用年龄、问题/任务、来源快照。
- [ ] 新增 SQLite/PostgreSQL 兼容迁移 `0008`，测试升级/降级。
- [ ] 提交 `feat: 增加教师任务单模型`。

### Task 2: 任务单服务与教师/公开 API

- [ ] 教师可创建任务单草稿，选择本机构已发布展项和推荐问题，发布生成随机活动码。
- [ ] 修订生成新版本；撤回使公开活动码 404；修复/恢复生成新版本，不覆盖历史。
- [ ] 草稿、跨机构展项、已撤回版本不能进入公开任务单。
- [ ] API：教师创建/列表/发布/撤回，公开按活动码读取；不接收学生答案字段。
- [ ] 提交 `feat: 增加研学任务单服务与接口`。

### Task 3: 公开任务页面与二维码

- [ ] `GET /task/{code}` 返回手机任务页面，显示活动有效期、展项、问题和资料来源。
- [ ] 页面明确“仅提供任务单浏览，不提交答案、不记录个人成绩”。
- [ ] 任务单二维码复用内部二维码服务，编码 `/task/{code}`；撤回后二维码目标 404。
- [ ] 无登录、无学生身份输入；动态文字使用 textContent。
- [ ] 提交 `feat: 增加研学任务公开页面`。

### Task 4: 教师任务工作区

- [ ] 管理页增加任务单创建器：标题、说明、适用年龄、有效期、已发布展项多选、问题勾选。
- [ ] 教师可预览、发布、复制链接、下载/打印页面、下载任务二维码。
- [ ] 教师仅看到本机构任务与已发布内容；编辑/审核员不可越权修改教师任务。
- [ ] 页面不提供答案提交、评分或完成率入口。
- [ ] 提交 `feat: 增加教师研学任务工作区`。

### Task 5: 匿名统计服务与管理查询

- [ ] 聚合统计：展项访问、模式使用、问答/检索、无结果、反馈类型、任务页面打开、发布版本与待审核数量。
- [ ] 所有计数按机构和 UTC 日期原子 upsert；公开事件不保存问题文本、IP、账号。
- [ ] 管理 API 仅返回本机构聚合值；支持日期范围查询；不跨机构。
- [ ] 管理页展示基础统计卡和按展项表格，明确“任务页访问，不是完成率”。
- [ ] 提交 `feat: 增加匿名聚合统计与教师视图`。

### Task 6: 基础弱网与版本缓存

- [ ] 注册 Service Worker 与 Web App Manifest，缓存静态资源和最近访问的公开讲解/任务页面文字。
- [ ] 页面显示内容版本/缓存版本；联网时检查新版本并替换，在线 404 清除缓存，离线只读文字。
- [ ] 离线输入问题禁用并保留，恢复网络后可重试；不缓存 DeepSeek 响应或密钥。
- [ ] 撤回内容在下次联网后失效，不展示新问答。
- [ ] 用 Node/浏览器行为测试验证版本更新、404 清理和离线限制。
- [ ] 提交 `feat: 增加公开页面基础弱网缓存`。

### Task 7: 端到端验收与部署说明

- [ ] HTTP E2E：编辑发布展项 → 教师创建任务 → 学生匿名浏览 → 任务打开计数 +1 → 展项撤回后任务/缓存失效。
- [ ] 隐私断言：任务与统计表中不存在学生姓名/答案/成绩/原始 IP。
- [ ] 全量测试、Alembic 空库升级、CI PostgreSQL、Node 行为检查。
- [ ] README、运营手册和 Render 环境说明更新；保持免费公共版与机构付费边界。
- [ ] 提交 `test: 验收教师任务、匿名统计与弱网缓存`。

完成计划 3 后才进入计划 4 的 12 个正式展项与商业上线硬化。
