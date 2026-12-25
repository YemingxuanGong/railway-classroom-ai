from app.config import load_settings


def test_current_project_runs_without_model_configuration(monkeypatch) -> None:
    # 不让开发者本机已有的 .env 影响测试，只检查变量缺失时的行为。
    monkeypatch.setattr("app.config.load_dotenv", lambda *_args, **_kwargs: False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)

    settings = load_settings()

    assert settings.llm_configured is False
