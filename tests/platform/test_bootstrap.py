from fastapi.testclient import TestClient

from app.platform.bootstrap import run_migrations


def test_render_bootstrap_runs_alembic_when_database_url_exists():
    calls = []

    def fake_runner(command, *, check):
        calls.append((command, check))

    ran = run_migrations("postgresql://user:pass@host/db", runner=fake_runner)

    assert ran is True
    assert len(calls) == 1
    assert calls[0][0][1:] == [
        "-m",
        "alembic",
        "upgrade",
        "head",
    ]
    assert calls[0][1] is True


def test_render_bootstrap_skips_local_runs_without_database_url():
    calls = []

    def fake_runner(command, *, check):
        calls.append((command, check))

    ran = run_migrations(None, runner=fake_runner)

    assert ran is False
    assert calls == []


def test_fastapi_startup_runs_migrations_when_database_url_is_configured(monkeypatch):
    import app.main as main_module

    calls = []
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@host/db")
    monkeypatch.setattr(main_module, "run_migrations", lambda url: calls.append(url) or True)
    monkeypatch.setattr(
        main_module,
        "bootstrap_from_environment",
        lambda session, environment: None,
    )
    async def no_retention_once(purge_once):
        return None

    async def no_worker(stop_event, **kwargs):
        await stop_event.wait()

    monkeypatch.setattr(main_module, "run_retention_safely", no_retention_once)
    monkeypatch.setattr(main_module, "periodic_retention_loop", no_worker)

    with TestClient(main_module.app):
        pass

    assert calls == ["postgresql://user:pass@host/db"]
