# 铁路小课堂（railway-classroom-ai）

铁路小课堂是一个面向学生的开源铁路科普问答项目，计划覆盖机车、车站、铁路历史和安全知识。项目采用检索增强生成（RAG）思路：先找资料证据，再生成回答，并让用户看见引用来源。

当前仓库处于 **第二阶段：BM25 资料检索**。页面可以接收问题并返回相关的原文片段与来源，但不会调用大模型生成回答。

## 当前已完成

- 中文响应式页面、运行状态和资料检索表单。
- `GET /api/health` 健康检查接口。
- `POST /api/retrieve` BM25 检索接口。
- 使用 `jieba` 对中文问题和资料进行分词。
- 把 Markdown 二级标题下的内容解析为独立检索片段。
- 按机车、车站、铁路历史、安全知识和铁路基础组织示例资料。
- 同时检查 BM25 分数和关键词覆盖率，证据不足时返回“资料不足”。
- 每条检索结果显示资料分类、原文片段、命中词和公开来源链接。
- 小型评测集和自动化测试。

## 当前未包含

- 模型调用、`/api/qa`、提示词和引用编号检查（第三阶段）。
- TXT/Markdown 上传与浏览器 IndexedDB（第四阶段）。
- 实时票务、列车运行状态、12306 接口或铁路内部信息。
- 根据检索片段生成自然语言答案。

## 环境要求

- Python 3.11 或更高版本，推荐 Python 3.12。
- 支持现代 JavaScript 的浏览器。
- Git 和可用的 GitHub 账号仅在上传代码时需要。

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

- 中文页面：<http://127.0.0.1:8000>
- 健康检查：<http://127.0.0.1:8000/api/health>
- 接口文档：<http://127.0.0.1:8000/docs>

当前阶段不需要 API 密钥。`.env.example` 中的变量仍为第三阶段预留，真实密钥只能保存在本机 `.env` 或部署平台的环境变量中。

## 网页使用

1. 打开首页并滚动到“第二阶段 · 检索工作台”。
2. 输入一个铁路知识问题，或点击示例问题。
3. 选择最多返回的资料条数并点击“检索资料”。
4. 查看命中的原文片段、分词结果和来源链接。
5. 如果页面显示“资料不足”，可以换用知识库中出现过的铁路术语。

检索工作台不会显示 AI 生成的回答。当前返回的内容都是项目内置的原文材料。

## 调用检索接口

```bash
curl http://127.0.0.1:8000/api/retrieve \
  -X POST \
  -H "Content-Type: application/json" \
  -d '{"question":"我国标准轨距是多少毫米？","top_k":3}'
```

也可以在 <http://127.0.0.1:8000/docs> 中直接填写参数调试。

命中资料时，响应结构如下，`results` 中的文本是知识库原文，不是模型回答：

```json
{
  "question": "我国标准轨距是多少毫米？",
  "status": "matched",
  "message": "已找到可用于后续回答的原始资料片段；当前阶段不会生成 AI 回答。",
  "results": [
    {
      "id": "railway-basics-01",
      "document_id": "railway-basics",
      "document_title": "铁路基础知识示例",
      "title": "什么是标准轨距？",
      "category": "铁路基础",
      "text": "轨距常用来说明铁路两条钢轨之间的距离……",
      "score": 6.9256,
      "matched_terms": ["我国", "标准", "轨距", "毫米"],
      "sources": [
        {
          "id": "S1",
          "title": "与0.2毫米较真",
          "publisher": "中国国家铁路集团有限公司网站（转载工人日报）",
          "url": "http://wap.china-railway.com.cn/xwzx/mtjj/workercn/202609/t20260901_159411.html"
        }
      ]
    }
  ]
}
```

没有足够证据时返回：

```json
{
  "question": "帮我查询明天的实时余票",
  "status": "insufficient_evidence",
  "message": "资料不足，现有知识库中没有找到足够相关的依据。",
  "results": []
}
```

## 检索方法与证据门槛

项目把每份 Markdown 文档的每个二级标题章节作为一个检索片段。问题和片段先经过中文分词，再使用 `rank_bm25` 计算相关度。

一个片段必须同时满足以下条件才会返回：

- BM25 分数不低于当前证据门槛。
- 问题中的有效检索词至少有 50% 出现在该片段的相关文本中。

这些规则用于减少“只命中一个通用词就回答问题”的情况。它们是透明、可测试的第一版规则，不是对所有自然语言问题的完整语义理解。

## 知识资料与来源

- `data/corpus/`：自行整理的短篇铁路科普 Markdown。
- `data/corpus/manifest.json`：文档编号、分类、文件路径和来源编号。
- `data/sources.json`：来源标题、发布机构、链接、发布日期和使用说明。
- `data/evaluation/retrieval-questions.json`：有答案和资料不足的检索评测题。
- `examples/sample-questions.md`：适合演示的检索问题。

正文由项目自行概括，用于核对公开事实，没有复制完整文章，也没有收录未经授权的内容。实际出行应遵循车站公告、现场标识和工作人员引导。

## 运行测试

```bash
pytest tests/ -v
```

测试覆盖：

- 资料解析、分类、来源编号和 Markdown 分段。
- BM25 排序、返回数量和相关片段命中。
- 资料不足问题不能通过证据门槛。
- 检索接口的正常响应和参数校验。
- 网页只调用 `/api/retrieve`，不存在 `/api/qa`。
- 小型评测集的召回率不低于 80%，不可回答的问题全部被拒绝。

测试不访问外部模型，也不需要 API 密钥。

## 当前目录

```text
app/
├─ corpus.py       # 读取资料、来源与 Markdown 分段
├─ retrieval.py    # 中文分词、BM25 与证据门槛
├─ schemas.py      # 检索接口请求和响应模型
├─ config.py       # 第三阶段使用的环境变量读取
└─ main.py         # 网页与 FastAPI 接口
public/            # HTML、CSS 和 JavaScript
data/              # 内置资料、来源、清单和评测题
examples/          # 示例检索问题
tests/             # 自动化测试
```

## 开源协议

项目代码与项目成员自行编写的文档采用 [MIT License](LICENSE)。外部来源只用于核对公开事实，其原始权利仍归原作者或原机构所有。
