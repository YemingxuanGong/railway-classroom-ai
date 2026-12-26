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
