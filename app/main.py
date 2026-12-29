"""铁路小课堂后端入口。

当前提供网页、BM25 资料检索和经过引用校验的 OpenAI 兼容问答。
"""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Mapping

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse

from app.config import load_settings
from app.corpus import Source, load_corpus
from app.documents import (
    DocumentTooLarge,
    UnsupportedDocumentType,
    parse_user_document,
    user_inputs_to_passages,
)
from app.llm import ModelNotConfigured, ModelRequestError, create_model
from app.platform.admin_catalog import router as admin_catalog_router
from app.platform.admin_router import router as staff_auth_router
from app.platform.bootstrap import bootstrap_from_environment, run_migrations
from app.platform.db import SessionLocal
from app.platform.public_router import router as public_router
from app.platform.stats_router import router as staff_stats_router
from app.platform.task_router import public_router as public_task_router
from app.platform.task_router import staff_router as staff_task_router
from app.platform.v1_seeding import seed_v1_from_environment
from app.platform.retention import (
    periodic_retention_loop,
    run_retention_once,
    run_retention_safely,
)
from app.qa import QAService
from app.retrieval import RetrievalEngine, SearchResult
from app.schemas import (
    QAEvidenceResult,
    QAResponse,
    ParsedDocument,
    ParseDocumentRequest,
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


@asynccontextmanager
async def lifespan(_: FastAPI):
    """部署环境配置数据库后，在服务启动前执行幂等迁移。"""

    database_url = os.getenv("DATABASE_URL")
    run_migrations(database_url)
    retention_stop: asyncio.Event | None = None
    retention_task: asyncio.Task | None = None
    if database_url:
        with SessionLocal() as session:
            bootstrap_from_environment(session, os.environ)
            seed_v1_from_environment(session, os.environ)
        purge_once = lambda: run_retention_once(SessionLocal)
        await run_retention_safely(purge_once)
        retention_stop = asyncio.Event()
        retention_task = asyncio.create_task(
            periodic_retention_loop(
                retention_stop,
                purge_once=purge_once,
            )
        )
    try:
        yield
    finally:
        if retention_stop is not None and retention_task is not None:
            retention_stop.set()
            await retention_task


app = FastAPI(
    title="铁路小课堂 API",
    description="铁路科普 AI 问答项目，提供 BM25 资料检索和有证据引用的兼容模型问答。",
    version="0.3.0-stage3",
    lifespan=lifespan,
)

app.include_router(staff_auth_router)
app.include_router(admin_catalog_router)
app.include_router(staff_task_router)
app.include_router(staff_stats_router)
app.include_router(public_task_router)
app.include_router(public_router)


@lru_cache(maxsize=1)
def get_qa_service() -> QAService:
    """按当前环境配置创建问答服务；缺少密钥时保留纯检索能力。"""

    return QAService(create_model(load_settings()))


def build_passage_result(
    result: SearchResult,
    sources: Mapping[str, Source],
) -> PassageResult:
    """把内部检索结果转换为公开接口结构。"""

    passage = result.passage
    return PassageResult(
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
                id=sources[source_id].id,
                title=sources[source_id].title,
                publisher=sources[source_id].publisher,
                url=sources[source_id].url,
            )
            for source_id in passage.source_ids
        ],
    )


def retrieval_context(
    request: RetrieveRequest,
) -> tuple[RetrievalEngine, Mapping[str, Source]]:
    """无上传片段时复用内置索引；有上传片段时为本次请求临时建立索引。"""

    if not request.user_passages:
        return RETRIEVAL_ENGINE, CORPUS.sources

    user_passages, user_sources = user_inputs_to_passages(request.user_passages)
    combined_sources = dict(CORPUS.sources)
    combined_sources.update(user_sources)
    engine = RetrievalEngine((*CORPUS.passages, *user_passages))
    return engine, combined_sources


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

    engine, sources = retrieval_context(request)
    outcome = engine.search(request.question, top_k=request.top_k)
    if not outcome.has_evidence:
        return RetrieveResponse(
            question=request.question,
            status="insufficient_evidence",
            message="资料不足，现有知识库中没有找到足够相关的依据。",
            results=[],
        )

    results = [build_passage_result(result, sources) for result in outcome.results]

    return RetrieveResponse(
        question=request.question,
        status="matched",
        message="已找到可用于后续回答的原始资料片段；当前阶段不会生成 AI 回答。",
        results=results,
    )


@app.post(
    "/api/documents/parse",
    response_model=ParsedDocument,
    tags=["个人资料"],
    summary="解析 TXT 或 Markdown，结果由浏览器自行保存",
)
def parse_document(request: ParseDocumentRequest) -> ParsedDocument:
    """只在本次请求中处理文本，不把用户资料写入服务器文件或数据库。"""

    try:
        return parse_user_document(request)
    except UnsupportedDocumentType as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except DocumentTooLarge as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc


@app.post(
    "/api/qa",
    response_model=QAResponse,
    tags=["有据问答"],
    summary="依据检索片段生成回答并校验引用",
)
def answer_question(
    request: RetrieveRequest,
    qa_service: QAService = Depends(get_qa_service),
) -> QAResponse:
    """先检索证据；证据不足时不调用模型，回答必须通过 E 编号检查。"""

    engine, sources = retrieval_context(request)
    outcome = engine.search(request.question, top_k=request.top_k)
    try:
        qa_result = qa_service.answer(request.question, outcome.results)
    except ModelNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ModelRequestError as exc:
        raise HTTPException(
            status_code=502,
            detail="模型服务暂时不可用，请稍后重试；原文资料检索仍可使用。",
        ) from exc

    evidence = [
        QAEvidenceResult(
            **build_passage_result(result, sources).model_dump(),
            evidence_id=f"E{index}",
        )
        for index, result in enumerate(outcome.results, start=1)
    ]
    return QAResponse(
        question=request.question,
        status=qa_result.status,
        answer=qa_result.answer,
        citation_ids=list(qa_result.citation_ids),
        message=qa_result.message,
        evidence=evidence,
    )


@app.get("/", include_in_schema=False)
def home_page() -> FileResponse:
    """返回无需前端构建工具即可打开的静态首页。"""

    return FileResponse(PUBLIC_DIR / "index.html")


@app.get("/admin", include_in_schema=False)
def admin_page() -> FileResponse:
    """返回不需要前端构建工具即可打开的展馆工作区。"""

    return FileResponse(PUBLIC_DIR / "admin.html")


@app.get("/register", include_in_schema=False)
def teacher_register_page() -> FileResponse:
    """返回教师自助注册页面。"""

    return FileResponse(PUBLIC_DIR / "register.html")


@app.get("/register.css", include_in_schema=False)
def teacher_register_stylesheet() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "register.css", media_type="text/css")


@app.get("/register.js", include_in_schema=False)
def teacher_register_script() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "register.js", media_type="text/javascript")


@app.get("/admin.css", include_in_schema=False)
def admin_stylesheet() -> FileResponse:
    """提供展馆工作区样式。"""

    return FileResponse(PUBLIC_DIR / "admin.css", media_type="text/css")


@app.get("/admin.js", include_in_schema=False)
def admin_script() -> FileResponse:
    """提供展馆工作区脚本；该文件不包含模型密钥。"""

    return FileResponse(PUBLIC_DIR / "admin.js", media_type="text/javascript")


@app.get("/stats-ui.js", include_in_schema=False)
def stats_ui_script() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "stats-ui.js", media_type="text/javascript")


@app.get("/styles.css", include_in_schema=False)
def stylesheet() -> FileResponse:
    """本地开发直接提供样式；Vercel 会从 public/ 目录通过 CDN 提供同一路径。"""

    return FileResponse(PUBLIC_DIR / "styles.css", media_type="text/css")


@app.get("/rail-theme.css", include_in_schema=False)
def railway_theme_stylesheet() -> FileResponse:
    """提供全站铁路展馆主题样式。"""

    return FileResponse(PUBLIC_DIR / "rail-theme.css", media_type="text/css")


@app.get("/rail-hero.svg", include_in_schema=False)
def railway_hero_illustration() -> FileResponse:
    """提供首页科普列车插画。"""

    return FileResponse(PUBLIC_DIR / "rail-hero.svg", media_type="image/svg+xml")


@app.get("/images/rail-landscape.jpg", include_in_schema=False)
def railway_landscape_photo() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "images" / "rail-landscape.jpg", media_type="image/jpeg")


@app.get("/images/rail-night-closeup.jpg", include_in_schema=False)
def railway_night_closeup_photo() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "images" / "rail-night-closeup.jpg", media_type="image/jpeg")


@app.get("/images/rail-night-platform.jpg", include_in_schema=False)
def railway_night_platform_photo() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "images" / "rail-night-platform.jpg", media_type="image/jpeg")


@app.get("/app.js", include_in_schema=False)
def application_script() -> FileResponse:
    """提供页面交互脚本。"""

    return FileResponse(PUBLIC_DIR / "app.js", media_type="text/javascript")


@app.get("/storage.js", include_in_schema=False)
def storage_script() -> FileResponse:
    """提供浏览器 IndexedDB 资料保存脚本。"""

    return FileResponse(PUBLIC_DIR / "storage.js", media_type="text/javascript")
