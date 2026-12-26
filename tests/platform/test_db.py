from sqlalchemy import text

from app.platform.db import create_database_engine, normalize_database_url


def test_sqlite_engine_can_execute_a_query(tmp_path):
    engine = create_database_engine(f"sqlite+pysqlite:///{tmp_path / 'test.db'}")
    with engine.connect() as connection:
        assert connection.execute(text("select 1")).scalar_one() == 1


def test_render_postgresql_urls_use_psycopg3_driver():
    assert normalize_database_url("postgresql://user:pass@host/db") == (
        "postgresql+psycopg://user:pass@host/db"
    )
    assert normalize_database_url("postgres://user:pass@host/db") == (
        "postgresql+psycopg://user:pass@host/db"
    )
    assert normalize_database_url("postgresql+psycopg://user:pass@host/db") == (
        "postgresql+psycopg://user:pass@host/db"
    )
    assert normalize_database_url("sqlite+pysqlite:///local.db") == "sqlite+pysqlite:///local.db"
