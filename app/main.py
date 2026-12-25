"""铁路小课堂第一阶段入口。

本阶段只提供网页骨架、健康检查和对一份示例资料的读取。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


PROJECT_ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = PROJECT_ROOT / "public"
DEMO_DOCUMENT_PATH = PROJECT_ROOT / "data" / "corpus" / "railway-basics.md"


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
    description="铁路科普 AI 问答项目。当前为第一阶段骨架，不提供模型问答。",
    version="0.1.0-stage1",
)


@app.get("/api/health", tags=["系统"], summary="检查服务和示例资料")
def health_check() -> dict[str, object]:
    """返回第一阶段的最小运行状态，不包含环境变量或模型密钥信息。"""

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


@app.get("/", include_in_schema=False)
def home_page() -> FileResponse:
    """返回无需前端构建工具即可打开的静态首页。"""

    return FileResponse(PUBLIC_DIR / "index.html")


# API 与文档路由先注册，再将静态资源挂到独立路径，避免首页吞掉接口请求。
app.mount("/static", StaticFiles(directory=PUBLIC_DIR), name="static")
