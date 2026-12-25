"""OpenAI 兼容 Chat Completions 模型适配层。"""

from __future__ import annotations

from typing import Any, Protocol

from openai import OpenAI

from app.config import Settings


class ChatModel(Protocol):
    """问答服务需要的最小模型接口，便于测试时注入模拟模型。"""

    def complete(self, *, system_prompt: str, user_prompt: str) -> str:
        """返回模型生成的文本。"""


class ModelNotConfigured(RuntimeError):
    """模型密钥、地址或名称没有配置完整。"""


class ModelRequestError(RuntimeError):
    """模型服务请求失败；对外只提供固定安全提示。"""


class OpenAICompatibleModel:
    """通过 OpenAI Python SDK 调用兼容的 Chat Completions 接口。"""

    def __init__(self, settings: Settings, *, client: Any | None = None) -> None:
        if not settings.llm_configured and client is None:
            raise ModelNotConfigured("模型配置不完整")

        self.model = settings.llm_model
        self._client = client or OpenAI(
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            timeout=settings.llm_timeout_seconds,
            max_retries=1,
        )

    def complete(self, *, system_prompt: str, user_prompt: str) -> str:
        """发送系统约束和用户证据，不把密钥写入提示词或错误信息。"""

        try:
            completion = self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            content = completion.choices[0].message.content
        except Exception as exc:
            raise ModelRequestError("模型请求失败") from exc

        if not isinstance(content, str) or not content.strip():
            raise ModelRequestError("模型返回了空内容")
        return content


def create_model(settings: Settings) -> OpenAICompatibleModel | None:
    """配置完整时创建模型客户端，否则让检索功能继续独立运行。"""

    if not settings.llm_configured:
        return None
    return OpenAICompatibleModel(settings)
