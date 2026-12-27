from pathlib import Path

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_public_qa_deployment_environment_is_documented_and_safe() -> None:
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    env_example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
    blueprint = yaml.safe_load((PROJECT_ROOT / "render.yaml").read_text(encoding="utf-8"))
    env_vars = {item["key"]: item for item in blueprint["services"][0]["envVars"]}

    for key in (
        "ANONYMOUS_IDENTITY_SECRET",
        "TRUST_PROXY_HEADERS",
        "TRUST_PROXY_HOPS",
        "PLATFORM_MONTHLY_BUDGET_CENTS",
    ):
        assert key in env_example
        assert key in env_vars
        assert key in readme

    assert env_vars["ANONYMOUS_IDENTITY_SECRET"].get("generateValue") is True
    assert "value" not in env_vars["ANONYMOUS_IDENTITY_SECRET"]
    assert env_vars["TRUST_PROXY_HEADERS"]["value"] == "true"
    assert env_vars["TRUST_PROXY_HOPS"]["value"] == "1"


def test_ci_checks_all_public_javascript_assets() -> None:
    workflow = (PROJECT_ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")

    for script in (
        "app.js",
        "storage.js",
        "admin.js",
        "task-ui.js",
        "exhibit.js",
        "exhibit-cache.js",
        "offline-cache.js",
        "sw.js",
        "stats-ui.js",
    ):
        assert f"node --check public/{script}" in workflow
