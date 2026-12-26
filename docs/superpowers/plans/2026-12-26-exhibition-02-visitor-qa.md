# 展馆 AI 讲解助手计划 2：访客扫码讲解与安全问答 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让访客无需注册即可扫码查看已审核展项、切换四种模式、提出问题并得到带证据引用的回答；覆盖异常状态、匿名反馈、限流与机构额度。

**Architecture:** 公开端只读取计划 1 已发布且不可变的内容版本。`public_service` 负责内容和证据构造，`public_qa` 负责展项优先、机构兜底的检索与模型调用，`feedback_service` 保存匿名反馈，`quota` 在模型调用前执行机构和平台额度。所有原始问答快照只短期保存，不记录访客身份。

**Tech Stack:** FastAPI、SQLAlchemy/Alembic、现有 BM25/DeepSeek 适配器、原生 HTML/CSS/JavaScript、pytest。

**Spec:** `docs/superpowers/specs/2026-12-26-exhibition-ai-v1-design.md`

## Global Constraints

- 访客免注册；不保存姓名、手机号、学校或原始 IP。
- 公开接口只能读取 `state=published` 且为展项当前 `published_version_id` 的内容。
- 当前展项证据不足时才可查询机构其他已发布内容，响应必须标注检索范围。
- 检索门槛未通过、来源冲突或引用校验失败时不得展示模型答案。
- 问题长度 2～300 字符；反馈选填意见最多 300 字符。
- 普通回答快照保存 24 小时；反馈快照保存 90 天；聚合统计长期保留。
- DeepSeek 只接收问题、模式、检索片段和必要标题，不接收账号或访客标识。
- 模型未配置/超时保留已检索原文；达到额度或预算时停止 AI，原文仍可用。
- 新增迁移为 `20261227_0003_public_qa.py`，不得修改已发布迁移。
- 保留现有科普、招聘、计划和计划 1 的全部测试行为。
- 全局预算熔断是硬上限；达到后即使 DeepSeek 返回错误也不得继续发起模型请求。

---

## File Structure

- `app/platform/public_models.py`：回答快照、反馈、用量和 AnonymousThrottle 模型。
- `app/platform/public_schemas.py`：公开 API 请求/响应模型。
- `app/platform/public_service.py`：读取已发布展项并构造经审核证据。
- `app/platform/public_qa.py`：展项优先检索、范围兜底、冲突、模型和异常状态。
- `app/platform/feedback_service.py`：创建、查询和处理匿名反馈。
- `app/platform/quota.py`：匿名频率、日额度、机构额度和预算熔断。
- `app/platform/public_router.py`：公开页面与问答/反馈 API。
- `public/exhibit.html`、`exhibit.css`、`exhibit.js`：手机扫码讲解页面。
- `migrations/versions/20261227_0003_public_qa.py`。
- `tests/platform/test_public_*.py`：公开读取、问答、反馈、额度和浏览器契约测试。

### Task 1: 公开问答持久化模型与迁移

**Files:**
- Create: `app/platform/public_models.py`
- Modify: `app/platform/db.py`
- Create: `migrations/versions/20261227_0003_public_qa.py`
- Create: `tests/platform/test_public_models.py`

**Interfaces:**
- `AnswerRecord`：`id, organization_id, exhibit_id, content_version_id, mode, retrieval_scope, status, question_json, answer_json, evidence_json, model_id, prompt_version, created_at, expires_at`。
- `Feedback`：`id, answer_id, organization_id, exhibit_id, content_version_id, feedback_type, comment, process_status, created_at, expires_at`。
- `UsageCounter`：以 `organization_id + usage_date` 唯一，保存 `ai_calls, retrieval_calls, no_result_count, feedback_count`。
- `AnonymousThrottle`：以 `key_hash + window_start` 唯一，保存短周期计数。

- [ ] **Step 1:** 写失败测试，证明回答、反馈、用量唯一键和 UTC 时间可保存、查询。
- [ ] **Step 2:** 运行 `python -m pytest tests/platform/test_public_models.py -q`，确认模型缺失失败。
- [ ] **Step 3:** 实现四个模型，导入到 `Base.metadata`，创建不改旧迁移的 `0003` 迁移。
- [ ] **Step 4:** 运行模型测试和 Alembic upgrade/downgrade。
- [ ] **Step 5:** 提交 `feat: 增加公开问答持久化模型`。

### Task 2: 公开展项读取与已审核证据构造

**Files:**
- Create: `app/platform/public_service.py`
- Create: `tests/platform/test_public_content.py`

**Interfaces:**
- `get_published_exhibit(db, org_slug, exhibit_slug) -> PublishedExhibitView`。
- `PublishedExhibitView` 含 `organization, exhibition, zone, exhibit, version, modes, sources`。
- `build_reviewed_evidence(view, mode) -> list[SearchResult]`，仅为请求模式生成一个可检索正文；模式正文为空时使用 `public`。
- 只返回当前发布版本和该版本绑定的已审核来源。

- [ ] **Step 1:** 写失败测试：草稿/待审/已撤回不可见；已发布四模式可见；跨机构 slug 不串数据。
- [ ] **Step 2:** 运行测试确认失败。
- [ ] **Step 3:** 实现只按 `Organization.slug + Exhibit.slug + published_version_id` 查询的服务和 DTO。
- [ ] **Step 4:** 验证证据文本来自审核版本，来源仅含该版本绑定来源。
- [ ] **Step 5:** 提交 `feat: 增加公开展项读取服务`。

### Task 3: 展项优先、机构兜底的证据检索

**Files:**
- Create: `app/platform/public_qa.py`
- Create: `tests/platform/test_public_retrieval.py`

**Interfaces:**
- `VisitorQuestion(org_slug, exhibit_slug, mode, question)`。
- `EvidencePlan(scope, evidence, conflict_group)`，`scope` 为 `exhibit/collection/unavailable/conflict`。
- `plan_evidence(db, question) -> EvidencePlan`。

- [ ] **Step 1:** 写失败测试：问题命中当前展项时 scope=`exhibit`；当前展项不命中但其他已发布展项命中时 scope=`collection`；均不命中时 `unavailable`。
- [ ] **Step 2:** 使用现有 `RetrievalEngine` 和公开模型的证据正文，不创建第二套 BM25。
- [ ] **Step 3:** 测试撤回/草稿内容不参与机构兜底。
- [ ] **Step 4:** 冲突组标记命中时返回 `conflict` 和双方来源，不进入模型。
- [ ] **Step 5:** 提交 `feat: 实现展项优先与机构范围检索`。

### Task 4: 安全问答编排与异常状态

**Files:**
- Modify: `app/platform/public_qa.py`
- Create: `tests/platform/test_public_qa.py`

**Interfaces:**
- `answer_public_question(db, question, model, quota) -> PublicAnswer`。
- 状态固定：`answered, insufficient_evidence, conflict, unverified, moderation_blocked, model_unavailable, quota_exhausted`。
- 成功回答保存 `AnswerRecord`，返回随机 `answer_id`、答案、引用、证据和范围。

- [ ] **Step 1:** 测试资料不足不调用模型；模型超时返回 `model_unavailable` 且保留证据。
- [ ] **Step 2:** 测试非法引用隐藏答案；来源冲突不调用模型；明显攻击/内部信息请求被前置拦截。
- [ ] **Step 3:** 复用现有 `OpenAICompatibleModel` 和引用校验规则，按模式限制篇幅；不发送访客标识。
- [ ] **Step 4:** 保存回答快照 24 小时和匿名计数；异常不泄露第三方错误文本。
- [ ] **Step 5:** 提交 `feat: 实现公开问答编排与异常降级`。

### Task 5: 匿名反馈

**Files:**
- Create: `app/platform/feedback_service.py`
- Create: `tests/platform/test_feedback.py`

**Interfaces:**
- `create_feedback(db, answer_id, feedback_type, comment) -> Feedback`。
- `feedback_type` 仅允许 `helpful/content_error/unresolved`；`comment` 最多 300 字符。
- 回答不存在或已超过 24 小时时返回统一 404。

- [ ] **Step 1:** 写失败测试：三类反馈成功；评论超长、未知类型、伪造 answer_id 失败；90 天 expires_at。
- [ ] **Step 2:** 实现反馈服务和按回答、展项、版本查询的管理员方法。
- [ ] **Step 3:** 反馈创建后更新 UsageCounter，不保存原始 IP。
- [ ] **Step 4:** 验证已发布内容不会被反馈自动改写。
- [ ] **Step 5:** 提交 `feat: 增加匿名问答反馈`。

### Task 6: 公开频率、机构和平台额度

**Files:**
- Create: `app/platform/quota.py`
- Create: `tests/platform/test_public_quota.py`

**Interfaces:**
- `PublicIdentity.from_request(request) -> str`：短期 HMAC 标识，不保存原始 IP。
- `check_public_rate(db, identity, action) -> None`。
- `reserve_ai_call(db, organization_id) -> QuotaReservation`。
- 默认：匿名每日 5 次 AI；AI 每分钟 5 次；检索每分钟 30 次。

- [ ] **Step 1:** 写失败测试：第 6 次匿名 AI 被拒绝；不同日恢复；并发预留不超过机构日额度和平台预算。
- [ ] **Step 2:** 使用数据库唯一键和事务预留，不依赖进程内存。
- [ ] **Step 3:** 模型调用失败可释放预留；成功消耗一次。平台月度硬上限达到后拒绝所有机构 AI。
- [ ] **Step 4:** 响应 429 或 `quota_exhausted`，并提示原文仍可看。
- [ ] **Step 5:** 提交 `feat: 增加公开问答频率与预算控制`。

### Task 7: 公开 API 与手机扫码页面

**Files:**
- Create: `app/platform/public_router.py`
- Modify: `app/platform/schemas.py` 或 `public_schemas.py`
- Modify: `app/main.py`
- Create: `public/exhibit.html`、`exhibit.css`、`exhibit.js`
- Create: `tests/platform/test_public_frontend.py`、`test_public_api.py`

**Interfaces:**
- `GET /exhibit/{org_slug}/{exhibit_slug}` 返回页面。
- `GET /api/public/exhibits/{org_slug}/{exhibit_slug}` 返回已审核内容、四模式、推荐问题和来源。
- `POST /api/public/ask`；`POST /api/public/feedback`。

- [ ] **Step 1:** 页面契约测试要求模式切换、推荐问题、输入框、证据区、反馈按钮、隐私入口；无注册表单。
- [ ] **Step 2:** API 返回公开模型，未知/未发布统一 404；使用纯文本前端渲染，禁止 innerHTML。
- [ ] **Step 3:** 手机页面展示当前内容版本、范围徽标、可展开 `[E1]` 和重试入口。
- [ ] **Step 4:** 断网显示基础已加载文字，提问按钮提示恢复网络；不实现离线模型。
- [ ] **Step 5:** 提交 `feat: 增加手机扫码讲解页面`。

### Task 8: 端到端验收与部署保护

**Files:**
- Create: `tests/platform/test_public_e2e.py`
- Modify: `.github/workflows/tests.yml`
- Modify: `README.md`、`render.yaml`

- [ ] **Step 1:** 用真实 HTTP 流程创建/审核发布展项，再以匿名访客读取、提问、引用失败、反馈、额度耗尽和撤回后 404。
- [ ] **Step 2:** 断言访客记录不含原始 IP/账号，普通问题文本不在反馈快照之外长期保存。
- [ ] **Step 3:** 运行全量测试、Alembic 从空库升级、Node 语法检查。
- [ ] **Step 4:** 更新部署说明，确保生产没有 DeepSeek 密钥时页面仍能显示已审核内容和资料不足状态。
- [ ] **Step 5:** 提交 `test: 验收公开扫码与安全问答流程`。

完成计划 2 后再编写“计划 3：教师任务、匿名统计与弱网缓存”。
