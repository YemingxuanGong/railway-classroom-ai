# 铁路小课堂（railway-classroom-ai）

铁路小课堂是一个面向学生的开源铁路科普问答项目，计划覆盖机车、车站、铁路历史和安全知识。项目采用检索增强生成（RAG）思路：先找资料证据，再生成回答，并让用户看见引用来源。

当前仓库处于 **第一阶段：项目骨架**。本阶段只验证页面、后端、健康接口、示例资料读取和基础测试，不提供问答、检索或上传功能。

## 当前已完成

- 中文响应式首页和第一阶段运行状态展示。
- `GET /api/health` 健康检查接口。
- 读取一份自己整理的示例铁路资料及其来源清单。
- FastAPI 自动接口文档。
- 环境变量示例、Git 忽略规则和基础测试。
- MIT 开源协议。

## 当前未包含

- BM25 检索与 `/api/retrieve`（第二阶段）。
- 模型调用、`/api/qa` 和引用检查（第三阶段）。
- TXT/Markdown 上传与浏览器 IndexedDB（第四阶段）。
- 模型调用代码、真实 API 密钥或任何铁路内部接口。
- 实时票务、列车运行状态和操作指导。

## 环境要求

- Python 3.11 或更高版本，推荐 Python 3.12。
- 支持现代 JavaScript 的浏览器。
- Git 仅在上传 GitHub 时需要。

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

启动后可访问：

- 中文首页：<http://127.0.0.1:8000>
- 健康检查：<http://127.0.0.1:8000/api/health>
- 接口文档：<http://127.0.0.1:8000/docs>

健康接口的正常响应示例：

```json
{
  "status": "ok",
  "service": "railway-classroom-ai",
  "stage": "skeleton",
  "demo_document": {
    "id": "railway-basics",
    "title": "铁路基础知识示例",
    "loaded": true
  }
}
```

## 环境变量

第一阶段不需要配置密钥。`.env.example` 中的变量为第三阶段预留，本地需要时复制为 `.env`，再填写自己有权使用的兼容接口信息。真实密钥只放在本机 `.env` 或部署平台的环境变量中。

```dotenv
LLM_API_KEY=
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=
```

`.env` 已被 `.gitignore` 忽略。不要把它改名为普通文件，也不要将密钥截图或粘贴到 issue、日志和聊天记录中。

## 运行测试

```bash
pytest tests/ -v
```

第一阶段测试覆盖：

- 健康接口返回的服务和阶段信息。
- 示例文档能否从项目目录读取。
- 首页和静态资源能否访问。
- 未配置模型时能否正常加载配置。

测试不访问网络，也不需要 API 密钥。

## 示例资料与来源

`data/corpus/railway-basics.md` 是第一阶段用于检查文件读取的短资料。`data/sources.json` 记录来源标题、发布机构、链接、访问日期和使用说明。正文由项目自行概括，只用于核对公开事实，没有复制完整原文，也没有收录未经授权的内容。

安全知识只用于一般科普。实际出行应遵循车站公告、现场标识和工作人员引导。

## 开源协议

项目代码与项目成员自行编写的文档采用 [MIT License](LICENSE)。外部来源只通过 `data/sources.json` 记录引用信息，其原始权利仍归原作者或原机构所有。
