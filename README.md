# 铁路小课堂（railway-classroom-ai）

[![自动测试](https://github.com/YemingxuanGong/railway-classroom-ai/actions/workflows/tests.yml/badge.svg)](https://github.com/YemingxuanGong/railway-classroom-ai/actions/workflows/tests.yml)

铁路小课堂是一个面向学生的开源铁路科普问答项目，覆盖机车、车站、铁路历史和安全知识。项目采用检索增强生成（RAG）：先在可靠资料中查找证据，再让兼容 OpenAI 接口的模型概括答案，并让用户查看原文和来源。

计划 4 增加 4 个展区、12 个正式展项内容包、完整隐私说明 `/privacy`、数据库备份恢复手册、预算熔断演练和 V1 试点验收。正式内容默认以待审核草稿导入，必须由不同账号人工确认后发布；现场三个湖南试点仍需真实机构参与。

基础铁路科普问答已完成第 1～5 阶段：项目骨架、BM25 检索、有据问答、浏览器本地资料上传和 Render 部署。展馆平台已完成计划 3：双人审核与版本治理、教师研学任务、匿名聚合统计和基础弱网缓存。

线上版本：<https://railway-classroom-ai.onrender.com>

> Render 免费实例长时间无人访问后会休眠，首次打开可能需要等待几十秒。

## 已实现功能

- 中文响应式页面，支持检索原文和生成带引用的科普回答。
- 全站使用铁路展馆纸感主题：轨道线、站牌、科普列车插画、研学车票和自然配色，覆盖首页、展项页、任务单、隐私页与管理工作区。
- `GET /api/health` 健康检查。
- `POST /api/retrieve` 中文 BM25 资料检索。
- `POST /api/qa` 基于检索证据的 OpenAI 兼容模型问答。
- `POST /api/documents/parse` 解析浏览器选择的 TXT 或 Markdown。
- 用户资料保存在当前浏览器的 IndexedDB，服务器不持久化上传内容。
- 回答只能使用检索片段，并必须通过与答案中 `[E1]` 标记一致的引用检查。
- 检索证据不足时直接拒绝回答，不调用模型。
- 模型返回非法 JSON、未知引用或标记不一致时隐藏答案，只展示原文。
- 内置资料包含公开来源、分类和来源编号。
- 内置知识库包含 21 个科普检索片段，以及首批 7 条经人工核对的铁路局招聘专业记录。
- 展馆平台支持机构、角色、内容审核、不可变版本、公开扫码、四种讲解模式、证据引用、匿名反馈和额度控制。
- 教师和机构负责人可以组合已发布展项，创建带有效期、活动码和二维码的只读研学任务单；不收集学生答案、成绩或身份。
- 教师可通过 `/register` 使用邮箱、学校邀请码和密码自助注册，初始角色固定为 `teacher`；邀请码错误会触发限流，机构负责人可在 `/admin` 的“成员与分权”中调整为编辑或审核角色，角色变更写入审计日志。
- `android/` 提供可安装的铁路小课堂 Android 客户端源码，包含独立图标与启动页、学生/访客和教师入口、网络错误提示、Render 冷启动等待与重新加载。客户端不包含任何模型密钥或教师邀请码。
- 管理端展示按机构和 UTC 日期汇总的匿名统计：展项访问、模式使用、问答/检索、无结果、反馈类型和任务页面访问次数。
- 公开检索使用铁路专业词典、常见同义词和 25% 的当前展项上下文门槛；当前模式未命中时先查同展项其他模式，再查其他展项。无结果进一步拆分为“资料未覆盖”和“模型证据不足”。
- 编辑器提交审核前会自动验证每个推荐问题能否从本展项正文检索到证据；无法命中的问题会阻止提交并指出具体模式和问题。
- 展项和任务页面支持基础弱网缓存：联网时核对并替换版本，在线 404 清除缓存，离线只读已审核文字，不缓存模型回答或密钥。
- 自动化测试覆盖检索、问答、引用校验、上传解析、机构隔离、公开扫码、教师任务、匿名统计、弱网缓存和页面约定。

## 计划 4：正式内容、隐私与运维硬化

- 正式内容包位于 `data/exhibition_v1`，包含 4 个展区、12 个展项、四种模式、推荐问题、公开来源和权利依据。
- `python -m app.platform.v1_cli validate` 静态验证内容包；`seed` 默认创建并提交待审核草稿，只有 `--publish --confirm-reviewed` 且编辑和审核账号不同时才发布。
- `python -m app.platform.v1_cli acceptance --org hunan-demo` 检查 4 个展区、12 个完整已发布展项和来源绑定。
- `/privacy` 提供完整隐私与数据说明，首页、展项页和任务页均提供入口；公开隐私页和样式进入基础离线缓存。
- `python -m app.platform.ops_cli backup-sqlite`、`verify-backup`、`restore-sqlite --confirm` 支持本地 SQLite 备份恢复；PostgreSQL 使用 `pg_dump --format=custom`、隔离库 `pg_restore` 和 Render 应用回滚流程。
- `python -m app.platform.ops_cli budget-drill` 在内存数据库中演练机构月预算和平台月度硬上限。
- 运维与试点步骤见 `docs/exhibition-operations-hardening.md` 和 `docs/exhibition-pilot-kit.md`。
- Render 免费实例不支持 Shell 时，可临时设置 `SEED_V1_CONTENT=true` 后重新部署；启动时只创建待审核草稿。人工核对后，再临时增加 `SEED_V1_PUBLISH=true` 和 `SEED_V1_CONFIRM_REVIEWED=true` 并重新部署，完成后删除这些临时变量。

## 数据与安全边界

- 不连接 12306，不查询实时余票、列车位置或铁路内部信息。
- 不提供获取非公开资料、进入铁路系统或绕过限制的方法。
- 用户上传只支持自己整理或有权使用的 TXT、Markdown 文本。
- 个人资料会明确标记为“用户上传资料（来源未核实）”。
- 用户资料在浏览器中保存；提问时会发送给本项目后端，选中的证据可能发送给配置的模型服务。

## 环境要求

- Python 3.11 或更高版本，推荐 Python 3.12。
- 支持现代 JavaScript 和 IndexedDB 的浏览器。
- Service Worker 缓存需要 HTTPS；本地开发可使用 `http://127.0.0.1` 或 `http://localhost`。

## 本地运行

### Windows PowerShell

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

### macOS 或 Linux

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

打开：

- 中文页面：<http://127.0.0.1:8000>
- 健康检查：<http://127.0.0.1:8000/api/health>
- 接口文档：<http://127.0.0.1:8000/docs>

## 模型配置

本地复制 `.env.example` 为 `.env`，填写自己有权使用的 OpenAI 兼容接口：

```dotenv
LLM_API_KEY=填写你的密钥
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=填写服务商提供的模型名称
LLM_TIMEOUT_SECONDS=30
```

模型名称需要与该兼容接口实际支持的模型一致。没有配置时，网页原文检索和个人资料功能仍可使用，“AI 有据回答”会提示尚未配置。`.env` 已被 `.gitignore` 忽略，真实密钥不能写进代码、README、前端脚本或提交历史。

## 使用网页

1. 在“本地资料”区域选择 TXT 或 `.md` 文件，填写标题和可选的作者或出处。
2. 点击“解析并保存在浏览器”。个人资料保存在当前浏览器的 IndexedDB。
3. 输入问题后点击“检索资料”，只看 BM25 检索到的原文片段。
4. 点击“AI 有据回答”，后端先检索证据，再调用模型并检查 `[E1]` 引用。
5. 回答下方会显示全部检索证据，实际引用的卡片使用绿色边框标记。
6. 删除个人资料后，它不再参与后续检索和问答。

个人资料最多 3 份、合计不超过 500 KB；单份不超过 300 KB 和 100000 个字符。换浏览器、换设备或清除站点数据后，个人资料不会自动同步。

可以先用 [演示上传文件](examples/uploads/railway-notes.md) 检查上传、刷新后保留和检索流程。

## 展馆扫码讲解

计划 1 和计划 2 为展馆场景增加独立的公开页面：

```text
https://railway-classroom-ai.onrender.com/exhibit/{机构标识}/{展项标识}
```

例如机构标识为 `hunan-demo`、展项标识为 `pantograph` 时，二维码指向：

```text
https://railway-classroom-ai.onrender.com/exhibit/hunan-demo/pantograph
```

只有审核员已发布且当前未撤回的展项才可访问。页面提供大众速览、学生学习、深入学习和教师版四种模式，先检索当前展项资料，证据不足时才按同机构已发布内容兜底。`[E1]` 引用可展开查看已审核原文和来源；资料不足、冲突来源、模型不可用、引用检查失败或匿名额度耗尽时不会显示未经验证的答案。

公开问答不要求注册，不保存姓名、手机号、学校或原始 IP。回答快照保留 24 小时，反馈拥有独立快照并保留 90 天，聚合统计长期保留。模型只接收问题、模式和已审核检索片段。

生产环境需要以下额外变量：

```text
ANONYMOUS_IDENTITY_SECRET=至少32字节随机密钥
TRUST_PROXY_HEADERS=true
TRUST_PROXY_HOPS=1
PLATFORM_MONTHLY_BUDGET_CENTS=250000
```

`ANONYMOUS_IDENTITY_SECRET` 只用于服务端 HMAC 匿名标识，不能写进前端或代码仓库。只有部署在 Render 这类可信代理后才将 `TRUST_PROXY_HEADERS` 设为 `true`；本地或未知代理环境保持 `false`。

公开任务读取与公开展项读取共用匿名限流保护：缺失 `ANONYMOUS_IDENTITY_SECRET` 时返回 503，超过频率限制时返回 429，被拒绝的请求不会增加任务页面访问次数。

## 教师研学任务、匿名统计与弱网缓存

机构负责人、内容编辑和审核员通过 `/admin` 管理展馆、来源、内容版本与审核流程；负责人和教师还可以创建研学任务单。任务单只引用当前已发布展项版本，生成随机活动码和公开地址：

```text
https://railway-classroom-ai.onrender.com/task/{活动码}
```

任务页面只提供文字浏览，不收集姓名、答案或成绩。教师工作区可复制链接、预览/打印或下载任务二维码。负责人、教师和审核员可查看本机构匿名统计；任务页面的数字只表示“任务页面访问次数”，不代表完成率。统计默认查询最近 30 天，可按 UTC 日期筛选，单次最多 366 天。

弱网缓存规则如下：

- 首次在线访问后，Service Worker 会缓存公开讲解/任务页面的静态外壳和最近访问的已审核文字。
- 再次联网时会重新请求当前内容版本并覆盖旧缓存；在线收到 404 时，会删除 Cache Storage 与页面 localStorage 中的旧副本。
- 断网时只允许查看缓存中的已审核文字，问题输入被禁用但已输入内容会保留；恢复网络后页面重新核对版本，再允许继续提问。
- `/api/public/ask`、反馈接口、工作人员接口、模型回答和密钥都不会进入公开缓存；不提供完整离线问答。
- 已发布任务固定使用创建时的已审核版本与来源快照，展项正常发布新版本不会改写旧任务。展项被撤回、任务单被撤回或过期，或任务引用的版本本身被撤回时，公开任务 API 立即返回 404 并清理浏览器缓存，二维码页面显示不可用；教师如需使用新版内容，应创建并发布新的任务版本。
- 在线请求发生网络错误且 Cache Storage 未命中时，页面会回退到浏览器 localStorage 中的已审核副本；在线收到 404 仍会清除本地缓存。

公开讲解和任务页面会在浏览器保存已审核文字与版本号，便于弱网阅读。清除站点数据会移除这些本地缓存，不影响服务器中的审核记录和聚合统计。

## 检索接口

```bash
curl http://127.0.0.1:8000/api/retrieve \
  -X POST \
  -H "Content-Type: application/json" \
  -d '{"question":"我国标准轨距是多少毫米？","top_k":3,"user_passages":[]}'
```

命中时返回 `status: "matched"` 和 `results`。证据不足时返回 `status: "insufficient_evidence"`、空结果和“资料不足”说明。

## 问答接口

```bash
curl http://127.0.0.1:8000/api/qa \
  -X POST \
  -H "Content-Type: application/json" \
  -d '{"question":"我国标准轨距是多少毫米？","top_k":3,"user_passages":[]}'
```

问答流程：

1. 使用 BM25 检索内置资料和本次请求提交的个人片段。
2. 如果分数或关键词覆盖率不达标，直接返回 `insufficient_evidence`，模型调用次数为零。
3. 把检索片段编号为 `E1`、`E2`……并作为唯一事实依据发送给模型。
4. 要求模型输出 `can_answer`、`answer` 和 `citation_ids`。
5. 检查 JSON 格式、引用编号、答案长度以及答案中的 `[E1]` 标记。
6. 检查失败时返回 `unverified` 和 `answer: null`，不公开未经核验的答案。

实时余票、票价、列车实时位置、晚点时间、内部调度口令、员工薪资、预测客流量、当前招聘报名状态、录用名单、全路不完整汇总和进入系统后台等请求会在检索前按范围边界处理，不调用模型。

响应中的 `evidence` 始终是后端检索到的原文，而不是模型生成内容。引用检查可以降低误引风险，但不能代替人工核对，因此页面始终展示原文。

## 个人资料解析接口

`POST /api/documents/parse` 接收浏览器读取出的文本：

```json
{
  "filename": "实验线笔记.md",
  "title": "实验线笔记",
  "source_label": "学生课程笔记",
  "text": "## 线路用途\n青岚磁浮实验线用于课程观察。"
}
```

后端只在本次请求中分段并返回结果，不写入服务器文件。前端随后把返回结果放入 IndexedDB。提问时，浏览器把已保存的片段作为 `user_passages` 发送；后端为本次请求临时建立合并 BM25 索引。

## 内置知识库

- `data/corpus/`：自行整理的短篇铁路科普 Markdown。
- `data/corpus/manifest.json`：文档编号、分类、文件路径和来源编号。
- `data/sources.json`：来源标题、发布机构、链接、日期和使用说明。
- `data/recruitment/records.json`：按年度、铁路局和学历整理的招聘公告专业索引。
- `data/evaluation/retrieval-questions.json`：28 条可回答问题和 15 条范围外问题的检索评测集。
- `examples/sample-questions.md`：演示问题。

正文由项目自行概括，用于核对公开事实；没有复制完整文章。安全知识只用于一般科普，实际出行应以车站公告、现场标识和工作人员引导为准。

## 铁路局招聘专业资料

`data/recruitment/records.json` 与科普资料分开维护，但会一起参与 BM25 检索。每条记录包含年度、铁路局、学历层次、公告名称、发布日期、官方链接、专业摘要和专业关键词。

首批已核对 6 个铁路局集团公司、2026 与 2027 两个年度的 7 条公告：

- 南宁局 2027 年本科及以上、专科高职公告。
- 青藏集团 2027 年本科及以上公告。
- 南昌局 2027 年专科高职公告。
- 北京局 2027 年专科高职公告。
- 乌鲁木齐局 2027 年本科及以上公告。
- 哈尔滨局 2026 年本科及以上公告。

当前是首批数据，不代表全部铁路局和全部历史年度。回答招聘专业问题时，系统会自动附加“以当年官方原公告岗位表为准”；不会判断现在是否还能报名，也不会把未收录的铁路局汇总成完整结论。资料来源和维护规则见 `data/recruitment/README.md`。

## 部署到 Render

仓库根目录的 `render.yaml` 已提供 Python 3.12 和 FastAPI 启动配置：

1. 使用 GitHub 登录 Render。
2. 打开 Blueprint 部署入口，选择 `YemingxuanGong/railway-classroom-ai`。
3. 确认创建免费 Web Service。
4. 部署完成后访问 Render 提供的 `onrender.com` 地址。

免费实例长时间无人访问后会休眠，下一次请求可能需要等待重新启动。个人资料保存在浏览器 IndexedDB，因此不依赖服务器磁盘或持久卷。

当前线上地址为 <https://railway-classroom-ai.onrender.com>。GitHub 的 `main` 分支更新后，Render Blueprint 会自动触发新部署。

生产环境的 Render Environment Variables 应至少包含：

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

- `DATABASE_URL` 使用 Render PostgreSQL 的连接串；服务启动时会自动执行 `alembic upgrade head`。不要把数据库密码、模型密钥或 `ANONYMOUS_IDENTITY_SECRET` 提交到 GitHub。
- `PUBLIC_BASE_URL` 用于展项和任务二维码，生产环境必须填写访客可访问的固定域名。
- `render.yaml` 会生成 `ANONYMOUS_IDENTITY_SECRET` 并设置代理与预算变量；数据库连接串、模型变量仍需在 Render 页面配置。
- 没有模型变量时，已审核内容浏览、任务单和检索仍可使用，AI 问答会显示暂不可用。
- `BOOTSTRAP_OWNER_PASSWORD` 和 `BOOTSTRAP_EDITOR_PASSWORD` 只用于首次创建演示账号，确认登录后应立即从 Render 删除。
- `TEACHER_REGISTRATION_ENABLED` 控制教师自助注册；`TEACHER_REGISTRATION_ORG_SLUG` 指定新教师默认加入的机构；`TEACHER_REGISTRATION_INVITE_CODE` 是至少 12 个字符的学校邀请码。缺少有效邀请码时注册自动关闭。公开注册固定授予 `teacher`，编辑、审核和负责人角色由机构负责人或平台管理命令分配。

## 免费公共版与机构付费边界

本仓库采用 MIT 开源协议，个人和学生可以免费本地运行或部署公共科普版。公共版提供通用铁路知识问答、示例资料、公开讲解阅读和浏览器本地资料体验，不承诺机构级服务时效、定制内容或私有化运维。

面向展馆、学校和研学机构的试点/付费版以机构隔离工作区、编辑与审核分离、来源与不可变版本、教师任务单与二维码、匿名统计、额度预算和后续私有化部署为边界。当前代码没有接入支付系统，正式收费采用合同或发票线下结算；收费前仍需结合实际部署完成合同、数据地域、生成式 AI 透明度和内容授权核对。后续多机构管理、语音/图片、学生提交答案、完整离线问答和私有化部署属于 V1.1/V2.0 范围。

## Vercel 配置说明

项目同样兼容 Vercel 的 FastAPI 运行时。导入 GitHub 仓库后，在项目的 Environment Variables 中配置模型变量即可；使用 Vercel 时不需要 `render.yaml`。

`public/` 中的 HTML、CSS 和 JavaScript 由 Vercel 静态提供；API 由 FastAPI 函数处理。Vercel 函数文件系统不是持久数据库，所以个人资料设计为浏览器 IndexedDB，不依赖函数实例的 `/tmp`。

## 测试

```bash
python -m pytest tests/ -v
```

测试不需要真实模型密钥，也不会访问外部模型。模拟模型覆盖：

- 合法回答与合法证据引用。
- 未知引用、缺失标记、非 JSON 和模型主动拒答。
- 检索失败时不调用模型。
- 模型配置缺失和提供方错误的安全提示。
- 用户 Markdown 和纯文本解析、限制、来源标记、参与检索与问答。
- 页面只调用当前阶段需要的接口，HTML 元素 ID 唯一。
- 公开页面不包含注册、密码字段、模型密钥或 `innerHTML`。
- 在线 404 会使已撤回展项的本地缓存失效，仅断网或网络故障时允许回退缓存。
- 公开问答验证展项优先范围、引用失败隐藏、匿名反馈、额度耗尽和撤回后 404。
- 教师任务单覆盖版本快照、有效期、二维码、撤回、展项撤回联动和无学生答案字段。
- 匿名统计覆盖原子 upsert、机构/日期隔离、角色权限、公开事件采集和隐私列断言。
- Service Worker 行为测试覆盖版本替换、在线 404 清除、离线回退、导航外壳和问答不缓存。

## 项目结构

```text
app/
├─ config.py       # 环境变量读取
├─ corpus.py       # 内置资料、分段和来源
├─ retrieval.py    # 中文分词、BM25 和证据门槛
├─ llm.py          # OpenAI 兼容模型适配
├─ qa.py           # 提示词、模型 JSON 和引用检查
├─ documents.py    # 用户文本解析与临时检索对象
├─ schemas.py      # API 请求响应模型
└─ main.py         # FastAPI 路由和静态页面
public/            # 原生页面、Service Worker、Manifest 与浏览器本地存储
app/platform/      # 机构、权限、内容和公开问答平台模块
data/              # 科普资料、招聘专业、来源和评测题
examples/          # 演示问题和上传文件
tests/             # 自动化测试
```

## 开源协议

项目代码与项目成员自行编写的文档采用 [MIT License](LICENSE)。外部来源只用于核对公开事实，其原始权利仍归原作者或原机构所有。
