import asyncio
import logging

from fastapi.testclient import TestClient

from app.platform.retention import periodic_retention_loop


def test_periodic_retention_runs_after_interval_and_stops_cleanly():
    async def scenario():
        stop_event = asyncio.Event()
        calls = []

        def purge_once():
            calls.append("purge")
            if len(calls) == 2:
                stop_event.set()

        task = asyncio.create_task(
            periodic_retention_loop(
                stop_event,
                interval_seconds=0.001,
                purge_once=purge_once,
            )
        )
        await asyncio.wait_for(task, timeout=1)
        assert calls == ["purge", "purge"]

    asyncio.run(scenario())


def test_periodic_retention_logs_safe_failure_and_continues():
    records = []

    class CaptureHandler(logging.Handler):
        def emit(self, record):
            records.append(self.format(record))

    target_logger = logging.getLogger("app.platform.retention")
    handler = CaptureHandler()
    previous_level = target_logger.level
    previous_disabled = target_logger.disabled
    target_logger.setLevel(logging.ERROR)
    target_logger.disabled = False
    target_logger.addHandler(handler)

    async def scenario():
        stop_event = asyncio.Event()
        calls = []

        def purge_once():
            calls.append("purge")
            if len(calls) == 1:
                raise RuntimeError("database-password-must-not-appear")
            stop_event.set()

        task = asyncio.create_task(
            periodic_retention_loop(
                stop_event,
                interval_seconds=0.001,
                purge_once=purge_once,
            )
        )
        await asyncio.wait_for(task, timeout=1)
        assert calls == ["purge", "purge"]

    try:
        asyncio.run(scenario())
    finally:
        target_logger.removeHandler(handler)
        target_logger.setLevel(previous_level)
        target_logger.disabled = previous_disabled

    captured = "\n".join(records)
    assert "公开数据保存期限清理失败" in captured
    assert "RuntimeError" in captured
    assert "database-password-must-not-appear" not in captured


def test_periodic_retention_stops_without_overlapping_wait():
    async def scenario():
        stop_event = asyncio.Event()
        calls = []

        def purge_once():
            calls.append("purge")

        task = asyncio.create_task(
            periodic_retention_loop(
                stop_event,
                interval_seconds=60,
                purge_once=purge_once,
            )
        )
        await asyncio.sleep(0.01)
        stop_event.set()
        await asyncio.wait_for(task, timeout=1)
        assert calls == []

    asyncio.run(scenario())


def test_app_lifespan_runs_retention_once_then_schedules_worker(monkeypatch):
    import app.main as main_module

    events = []

    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@host/db")
    monkeypatch.setattr(main_module, "run_migrations", lambda url: events.append("migrate") or True)
    monkeypatch.setattr(
        main_module,
        "bootstrap_from_environment",
        lambda session, environment: events.append("bootstrap"),
    )

    async def fake_retention_once(purge_once):
        events.append("retention-once")

    async def fake_worker(stop_event, **kwargs):
        events.append("worker-start")
        await stop_event.wait()
        events.append("worker-stop")

    monkeypatch.setattr(main_module, "run_retention_safely", fake_retention_once)
    monkeypatch.setattr(main_module, "periodic_retention_loop", fake_worker)

    with TestClient(main_module.app):
        assert events[:3] == ["migrate", "bootstrap", "retention-once"]
        assert "worker-start" in events

    assert events[-1] == "worker-stop"
