"""应用配置。

当前阶段不会调用模型，但提前定义读取方式，确保后续阶段不会把密钥写进代码。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True, slots=True)
class Settings:
    """运行应用所需的配置，不在日志或接口中输出密钥。"""

    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = ""
    llm_timeout_seconds: float = 30.0

    @property
    def llm_configured(self) -> bool:
        """判断三项模型配置是否齐全，不验证外部服务是否可用。"""

        return bool(self.llm_api_key and self.llm_base_url and self.llm_model)


def load_settings() -> Settings:
    """从本地 .env 和系统环境变量读取配置。

    已存在的系统环境变量优先，因此部署平台上的配置不会被项目目录中的文件覆盖。
    """

    load_dotenv(PROJECT_ROOT / ".env", override=False)
    timeout_text = os.getenv("LLM_TIMEOUT_SECONDS", "30").strip()
    try:
        timeout_seconds = float(timeout_text)
    except ValueError:
        timeout_seconds = 30.0
    if not 1 <= timeout_seconds <= 120:
        timeout_seconds = 30.0

    return Settings(
        llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
        llm_base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").strip(),
        llm_model=os.getenv("LLM_MODEL", "").strip(),
        llm_timeout_seconds=timeout_seconds,
    )
