# 铁路小课堂（railway-classroom-ai）

[![自动测试](https://github.com/YemingxuanGong/railway-classroom-ai/actions/workflows/tests.yml/badge.svg)](https://github.com/YemingxuanGong/railway-classroom-ai/actions/workflows/tests.yml)

铁路小课堂是一个面向学生的开源铁路科普问答项目，覆盖机车、车站、铁路历史和安全知识。项目采用检索增强生成（RAG）：先在可靠资料中查找证据，再让兼容 OpenAI 接口的模型概括答案，并让用户查看原文和来源。

当前已完成本项目的第 1～5 阶段：项目骨架、BM25 检索、有据问答、浏览器本地资料上传和 Render 部署。

线上版本：<https://railway-classroom-ai.onrender.com>

> Render 免费实例长时间无人访问后会休眠，首次打开可能需要等待几十秒。

## 已实现功能

- 中文响应式页面，支持检索原文和生成带引用的科普回答。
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
- 自动化测试覆盖检索、问答、引用校验、上传解析、机构隔离、公开扫码和页面约定。

## 数据与安全边界

- 不连接 12306，不查询实时余票、列车位置或铁路内部信息。
- 不提供获取非公开资料、进入铁路系统或绕过限制的方法。
- 用户上传只支持自己整理或有权使用的 TXT、Markdown 文本。
- 个人资料会明确标记为“用户上传资料（来源未核实）”。
- 用户资料在浏览器中保存；提问时会发送给本项目后端，选中的证据可能发送给配置的模型服务。

## 环境要求

- Python 3.11 或更高版本，推荐 Python 3.12。
- 支持现代 JavaScript 和 IndexedDB 的浏览器。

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

需要开放 AI 问答时，在 Render 项目的 Environment Variables 中添加 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`，可选 `LLM_TIMEOUT_SECONDS`。没有模型变量时，检索和个人资料功能仍可使用。

公开扫码页面还需要 `ANONYMOUS_IDENTITY_SECRET`。缺少该变量时，公开接口会返回 503 保护状态，已审核内容不会被错误暴露或绕过限流。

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
public/            # 原生 HTML、CSS、JavaScript 与 IndexedDB
app/platform/      # 机构、权限、内容和公开问答平台模块
data/              # 科普资料、招聘专业、来源和评测题
examples/          # 演示问题和上传文件
tests/             # 自动化测试
```

## 开源协议

项目代码与项目成员自行编写的文档采用 [MIT License](LICENSE)。外部来源只用于核对公开事实，其原始权利仍归原作者或原机构所有。
