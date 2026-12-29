# 展馆内容工作区运行手册

## 1. 初始化数据库

在项目根目录执行：

```powershell
python -m alembic upgrade head
```

如果本地没有 `DATABASE_URL`，默认使用 SQLite 文件 `data/platform.db`。生产环境必须设置 PostgreSQL 连接字符串。

Render 的启动命令会先运行 `python -m app.platform.bootstrap`；设置 `DATABASE_URL` 后它会自动执行 `alembic upgrade head`，未设置时跳过，因此不影响本地静态启动。

首次云端初始化可在 Render 临时设置 `BOOTSTRAP_OWNER_PASSWORD` 和 `BOOTSTRAP_EDITOR_PASSWORD`（均至少 10 个字符）。服务启动时会幂等创建 `hunan-demo` 机构以及 `owner@hunan-demo.local`、`editor@hunan-demo.local` 两个账号。看到部署 Live 并确认可以登录后，立即从 Render 删除这两个变量；数据库只保存 Argon2 密码哈希，不保存环境变量中的明文密码。

生产环境设置 `PUBLIC_BASE_URL` 为面向访客的固定公网地址。展项发布后，管理页面会出现“下载二维码 SVG”链接；二维码只允许为已发布展项生成，并使用该固定地址，避免因本地调试或代理域名生成不可扫描的错误链接。

公开问答限流要求设置随机且保密的 `ANONYMOUS_IDENTITY_SECRET`，它只用于生成按日轮换的 HMAC 访客标识，不保存原始 IP。`PLATFORM_MONTHLY_BUDGET_CENTS` 是全平台每月 AI 调用预算；当前每次调用按 10 分估算，达到上限后所有机构停止模型调用但仍可阅读原文。生产可用额度必须在合同和实际模型计费基础上调整。部署在 Render 这类可信反向代理后设置 `TRUST_PROXY_HEADERS=true`，并用 `TRUST_PROXY_HOPS` 声明可信代理跳数（默认 1），服务从 `X-Forwarded-For` 右侧按可信跳数选择客户端地址，忽略客户端伪造的前缀；本地或未知代理环境必须保持 `false`。

## 1.1 生产环境配置

生产部署必须显式设置以下两个环境变量，并保存到平台密钥管理而不是代码仓库：

```text
APP_ENV=production
DATABASE_URL=postgresql+psycopg://用户:密码@主机:端口/数据库名
```

- `APP_ENV=production` 会让工作人员会话 Cookie 带 `Secure` 标志；缺少该配置时 Cookie 会以不安全方式设置。
- `DATABASE_URL` 使用 PostgreSQL 连接串；`.env.example` 中的 SQLite 默认值只用于本地开发。
- 数据库迁移、备份与恢复均针对 `DATABASE_URL` 指向的实例执行。
- 工作人员登录失败会按邮箱标识和客户端标识进行限流，失败记录以哈希形式保存，不保存明文邮箱和原始 IP。

## 1.2 Render 环境变量清单

Render 项目的 Environment Variables 至少应配置：

```text
APP_ENV=production
DATABASE_URL=postgresql+psycopg://用户:密码@主机:端口/数据库名
PUBLIC_BASE_URL=https://railway-classroom-ai.onrender.com
LLM_API_KEY=填写有权使用的模型密钥
LLM_BASE_URL=填写兼容 OpenAI 的接口地址
LLM_MODEL=填写服务商模型名
LLM_TIMEOUT_SECONDS=30
ANONYMOUS_IDENTITY_SECRET=至少32字节随机密钥
TRUST_PROXY_HEADERS=true
TRUST_PROXY_HOPS=1
PLATFORM_MONTHLY_BUDGET_CENTS=250000
```

- 数据库连接串、模型密钥和匿名标识密钥只保存在 Render 密钥管理中，不写入代码、前端脚本、README 或提交历史。
- `PUBLIC_BASE_URL` 必须设置为访客实际访问的固定公网地址；否则展项和任务二维码可能指向本地或临时域名。
- `render.yaml` 会生成 `ANONYMOUS_IDENTITY_SECRET` 并设置 `PUBLIC_BASE_URL`、代理与预算变量；模型变量和数据库连接串需要在 Render 页面单独配置。
- `BOOTSTRAP_OWNER_PASSWORD` 与 `BOOTSTRAP_EDITOR_PASSWORD` 仅用于首次创建演示机构账号，确认登录后立即删除。
- Render 每次部署启动时会执行 `python -m app.platform.bootstrap`，在设置 `DATABASE_URL` 后自动运行 Alembic 迁移到最新版本。

## 2. 创建机构和工作人员

下面的命令会通过交互提示输入密码，密码不会出现在命令行或日志中。

```powershell
python -m app.platform.cli create-org --slug hunan-demo --name "湖南铁路装备科普虚拟展"
python -m app.platform.cli create-staff --email editor@example.invalid
python -m app.platform.cli create-staff --email reviewer@example.invalid
python -m app.platform.cli assign-role --email editor@example.invalid --org hunan-demo --role editor
python -m app.platform.cli assign-role --email reviewer@example.invalid --org hunan-demo --role reviewer
```

## 2.1 教师自助注册与机构内分权

- 公开注册页为 `/register`，登录页和注册页均提供互相跳转入口。教师使用邮箱、学校邀请码和至少 10 个字符的密码注册。
- 新注册账号固定进入 `TEACHER_REGISTRATION_ORG_SLUG` 指定的机构，服务端固定授予 `teacher` 角色；客户端提交 `owner`、`editor` 或 `reviewer` 会被拒绝。
- `TEACHER_REGISTRATION_ENABLED=true` 且 `TEACHER_REGISTRATION_INVITE_CODE` 至少为 12 个字符时开放注册；任一条件不满足时注册入口自动关闭。邀请码只保存在 Render 密钥管理或本地 `.env`，不能写入仓库、前端脚本或公开材料。
- 可使用 `python -c "import secrets; print(secrets.token_urlsafe(18))"` 生成邀请码。更换邀请码并重新部署后，旧邀请码立即失效。
- 同一邮箱或客户端在 15 分钟内累计 5 次邀请码错误后会被限流 15 分钟。系统只保存邮箱和客户端的 SHA-256 哈希，不保存尝试输入的邀请码或密码。
- 机构负责人登录 `/admin` 后，在“成员与分权”中查看本机构成员，并将普通成员调整为 `teacher`、`editor` 或 `reviewer`。负责人角色仍只能通过平台管理命令调整。
- 角色调整立即生效并写入审计日志。`editor` 提交的内容必须由另一名 `reviewer` 或 `owner` 审核，系统仍禁止提交者批准自己的版本。
- 当前已增加学校邀请码和失败限流，但尚未接入邮箱验证码或密码找回。面向真实学校长期开放时，应继续接入邮箱验证和找回流程；新账号的初始权限仅限任务单与匿名统计。

## 3. 打开工作区

启动服务后访问 `http://127.0.0.1:8000/admin`。工作区只调用 `/api/staff/*`，不包含模型密钥。

## 4. 发布一条展项讲解

1. 以审核员登录，在“资料来源”中录入来源标题、发布机构、链接、日期和权利依据，新增一条已审核来源。
2. 切换到编辑账号，在“展馆与展区”中先创建或选择展馆，再创建或选择所属展区。
3. 在“展项”中选择所属展区，填写展项标识和名称，点击“创建展项草稿”。
4. 在“内容版本”的当前展项选择器中选择刚创建的展项，再从**内容版本选择器**中选择草稿。
5. 填写大众速览、学生学习、深入学习和教师版四个模式的标题、正文与推荐问题。
6. 在“已审核来源”区域勾选已审核来源，点击保存草稿，再点击“提交审核”。
7. 切换到审核员账号，依次选择展馆、展区、展项，并在内容版本选择器中选择待审核版本。
8. 填写审核意见，点击“审核发布”。编辑账号不能批准自己提交的版本。

提交审核时系统会检查推荐问题。每个推荐问题必须能从当前展项当前模式或同一展项的其他模式检索到证据，否则提交会返回需要修改的模式和问题。请把“画出能量路径、设计检查表、分组讨论”等课堂指令放入教学内容或研学任务单，不要填写为可点击的知识问答。

## 5. 撤回与恢复

- 审核员选择展馆、展区、展项后，在内容版本选择器中选中当前发布版本，填写撤回原因并点击“撤回”。
- 编辑可以在内容版本选择器中选择已发布、已被替代或已撤回版本，再点击“恢复为新草稿”；恢复操作不会修改历史版本。

## 5.1 教师任务单与匿名统计

- 机构负责人和教师登录 `/admin` 后进入“研学任务单”区域，填写标题、说明、适用年龄和可选有效期，只能选择本机构当前已发布展项及其推荐问题。
- 创建后先保存为草稿；点击“发布任务单”后生成可分享的活动码链接和任务二维码。二维码编码 `/task/{活动码}`，撤回或失效后不再允许下载二维码。
- 教师可预览/打印任务页面、复制链接、下载二维码和撤回任务单。教师任务单只提供文字浏览，不收集学生姓名、答案、成绩，也不计算完成率。
- 负责人、教师和审核员可在管理页“匿名使用统计”区域查看本机构数据；编辑角色不能读取统计 API。
- 统计默认最近 30 天，可按 UTC 日期筛选，单次最多 366 天。无结果总数同时展示“资料未覆盖”和“模型证据不足”两个原因计数；历史版本只有总数，新版本开始按原因累计。统计只保存机构和日期聚合计数，不保存问题原文、原始 IP、账号或学生信息。
- “任务页面访问次数”只表示公开任务 API 被打开的次数，不是学生人数或完成率。

## 5.2 展项撤回与任务失效

- 任务单快照记录创建时引用的展项和 `content_version_id`，不会随展项修订自动漂移。
- 公开任务接口每次读取都会核对引用版本仍属于该机构展项，且处于已发布或已被正常替代的状态；同时展项必须仍有当前已发布版本。展项被撤回、任务单被撤回或过期，或任务引用的版本本身被撤回时，公开任务 API 立即返回 404，任务页面显示不可用并清理已核对的浏览器缓存；任务打开计数不会继续增加，工作人员也不再允许下载二维码。
- 展项正常发布新版本后，已有任务单仍按固定快照继续公开。若教师希望任务单使用新版内容，需要创建并发布新的任务版本；历史任务版本不会被静默改写。
- 浏览器已缓存的旧文字在设备离线时可能仍能只读查看；下一次联网请求收到 404 后会清理 Cache Storage 和 localStorage。系统无法在设备未联网时远程擦除本机缓存，因此正式运营时应向访客说明这一弱网限制。

## 6. 备份

使用数据库自己的备份命令。SQLite 可直接复制 `data/platform.db`，PostgreSQL 使用管理平台的定时备份和恢复能力。恢复后重新执行 `alembic upgrade head` 检查结构一致。

## 7. 公开扫码页面

审核发布展项后，二维码地址格式为：

```text
https://railway-classroom-ai.onrender.com/exhibit/{机构标识}/{展项标识}
```

公开问答生产环境必须配置：

```text
ANONYMOUS_IDENTITY_SECRET=至少32字节随机值
TRUST_PROXY_HEADERS=true
TRUST_PROXY_HOPS=1
PLATFORM_MONTHLY_BUDGET_CENTS=250000
```

Render Blueprint 会生成 `ANONYMOUS_IDENTITY_SECRET` 并设置后三项。已有服务需要手动同步 Blueprint 或在 Render Environment 中补充。没有 `ANONYMOUS_IDENTITY_SECRET` 时公开接口返回 503，已发布内容和访问保护不会被绕过。公开展项读取与公开任务读取每分钟各 30 次，反馈每分钟 10 次，匿名 AI 每分钟 5 次且每日 5 次；被拒绝的公开任务请求不会增加任务页面访问次数。

回答记录保留 24 小时，反馈及其问题和回答快照保留 90 天，聚合用量计数长期保留。到期清理可调用 `app.platform.retention.purge_expired_public_data`；正式运营时应由计划任务按日执行并记录处理数量。

## 7.1 弱网缓存与部署验证

- `/sw.js`、`/manifest.webmanifest`、`/offline-cache.js`、`/app-icon.svg`、`/exhibit.html` 和 `/task.html` 由服务端显式提供；`/sw.js` 返回 `Cache-Control: no-cache` 与 `Service-Worker-Allowed: /`。
- 生产环境必须使用 HTTPS；Render 默认提供 HTTPS。更新公开页面外壳或缓存清单时，修改 `public/offline-cache.js` 中的 `CACHE_VERSION` 并重新部署。
- 上线后先在手机浏览器在线打开一个已发布展项及一个有效任务单，再开启飞行模式验证：已访问页面可以只读查看，问题输入被禁用但已输入文字保留，反馈与提问不会离线提交。
- 恢复网络后页面会自动重新请求当前内容版本；若内容已撤回或替换，公开接口返回 404，页面清除旧文字与本地缓存。
- 不要把模型回答、密钥或完整离线问答设计成缓存内容；当前离线能力只覆盖已审核文字、来源摘要、任务单和版本号。

## 8. 计划 4 正式内容、隐私与运维命令

- 完整隐私说明位于 `/privacy`，静态文件为 `public/privacy.html` 和 `public/privacy.css`；首页、展项页和任务页均提供入口。
- 正式内容包位于 `data/exhibition_v1`。先执行 `python -m app.platform.v1_cli validate`，再由编辑和审核账号人工核对。
- 导入命令：`python -m app.platform.v1_cli seed --org hunan-demo --editor-email editor@hunan-demo.local --reviewer-email owner@hunan-demo.local`。不带发布参数时只创建并提交待审核草稿。
- 只有人工确认后才增加 `--publish --confirm-reviewed`；编辑与审核必须是不同账号，已有已发布 slug 不会被无痕覆盖。
- 验收命令：`python -m app.platform.v1_cli acceptance --org hunan-demo`。退出码为 0 表示已有 4 个展区、12 个完整发布展项和有效来源。
- 本地 SQLite 备份与验证使用 `python -m app.platform.ops_cli backup-sqlite` 和 `verify-backup`；恢复必须停止写入并显式传入 `--confirm`。
- Render PostgreSQL 备份、隔离库恢复、应用回滚和事故处理见 `docs/exhibition-operations-hardening.md`。
- 预算熔断本地演练使用 `python -m app.platform.ops_cli budget-drill`；生产演练仅在维护窗口调整临时预算，完成后恢复并记录。
- 3 个湖南试点的 4 周交付、内容授权、合同和验收表见 `docs/exhibition-pilot-kit.md`。
- Render 免费实例没有 Shell 时，可在 Environment Variables 临时设置 `SEED_V1_CONTENT=true` 并重新部署。启动只导入待审核草稿；人工审核后再设置 `SEED_V1_PUBLISH=true` 和 `SEED_V1_CONFIRM_REVIEWED=true` 重新部署。发布完成后删除临时变量。
