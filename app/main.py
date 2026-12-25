"""铁路小课堂后端入口。

当前提供网页、健康检查和第二阶段 BM25 资料检索，不调用模型生成回答。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.corpus import load_corpus
from app.retrieval import RetrievalEngine
from app.schemas import (
    PassageResult,
    RetrieveRequest,
    RetrieveResponse,
    SourceReference,
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = PROJECT_ROOT / "public"
DEMO_DOCUMENT_PATH = PROJECT_ROOT / "data" / "corpus" / "railway-basics.md"

CORPUS = load_corpus()
RETRIEVAL_ENGINE = RetrievalEngine(CORPUS.passages)


@dataclass(frozen=True, slots=True)
class DemoDocument:
    """从 Markdown 示例资料中读取出的最小信息。"""

    id: str
    title: str
    text: str


def load_demo_document(path: Path = DEMO_DOCUMENT_PATH) -> DemoDocument:
    """读取示例资料，并把首个一级标题作为展示标题。"""

    text = path.read_text(encoding="utf-8").strip()
    title = next(
        (line.removeprefix("# ").strip() for line in text.splitlines() if line.startswith("# ")),
        "",
    )
    if not title:
        raise ValueError("示例资料缺少一级标题")

    return DemoDocument(id="railway-basics", title=title, text=text)


app = FastAPI(
    title="铁路小课堂 API",
    description="铁路科普 AI 问答项目。当前提供 BM25 资料检索，不提供模型问答。",
    version="0.2.0-stage2",
)


@app.get("/api/health", tags=["系统"], summary="检查服务和示例资料")
def health_check() -> dict[str, object]:
    """返回最小运行状态，不包含环境变量或模型密钥信息。"""

    document = load_demo_document()
    return {
        "status": "ok",
        "service": "railway-classroom-ai",
        "stage": "skeleton",
        "demo_document": {
            "id": document.id,
            "title": document.title,
            "loaded": True,
        },
    }


@app.post(
    "/api/retrieve",
    response_model=RetrieveResponse,
    tags=["资料检索"],
    summary="检索铁路资料，不生成 AI 回答",
)
def retrieve(request: RetrieveRequest) -> RetrieveResponse:
    """用 BM25 查找原文片段，并应用分数与关键词覆盖门槛。"""

    outcome = RETRIEVAL_ENGINE.search(request.question, top_k=request.top_k)
    if not outcome.has_evidence:
        return RetrieveResponse(
            question=request.question,
            status="insufficient_evidence",
            message="资料不足，现有知识库中没有找到足够相关的依据。",
            results=[],
        )

    results = []
    for result in outcome.results:
        passage = result.passage
        results.append(
            PassageResult(
                id=passage.id,
                document_id=passage.document_id,
                document_title=passage.document_title,
                title=passage.title,
                category=passage.category,
                text=passage.text,
                score=round(result.score, 4),
                matched_terms=list(result.matched_terms),
                sources=[
                    SourceReference(
                        id=CORPUS.sources[source_id].id,
                        title=CORPUS.sources[source_id].title,
                        publisher=CORPUS.sources[source_id].publisher,
                        url=CORPUS.sources[source_id].url,
                    )
                    for source_id in passage.source_ids
                ],
            )
        )

    return RetrieveResponse(
        question=request.question,
        status="matched",
        message="已找到可用于后续回答的原始资料片段；当前阶段不会生成 AI 回答。",
        results=results,
    )


@app.get("/", include_in_schema=False)
def home_page() -> FileResponse:
    """返回无需前端构建工具即可打开的静态首页。"""

    return FileResponse(PUBLIC_DIR / "index.html")


# API 与文档路由先注册，再将静态资源挂到独立路径，避免首页吞掉接口请求。
app.mount("/static", StaticFiles(directory=PUBLIC_DIR), name="static")
