from types import SimpleNamespace

from app.config import Settings
from app.llm import OpenAICompatibleModel


class FakeCompletions:
    def __init__(self) -> None:
        self.arguments: dict | None = None

    def create(self, **kwargs):
        self.arguments = kwargs
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="{\"ok\":true}"))]
        )


def test_openai_compatible_adapter_uses_configured_model_and_messages() -> None:
    completions = FakeCompletions()
    sdk_client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    settings = Settings(
        llm_api_key="test-placeholder",
        llm_base_url="https://example.invalid/v1",
        llm_model="test-model",
    )

    model = OpenAICompatibleModel(settings, client=sdk_client)
    content = model.complete(system_prompt="系统要求", user_prompt="用户问题")

    assert content == '{"ok":true}'
    assert completions.arguments["model"] == "test-model"
    assert completions.arguments["messages"] == [
        {"role": "system", "content": "系统要求"},
        {"role": "user", "content": "用户问题"},
    ]
