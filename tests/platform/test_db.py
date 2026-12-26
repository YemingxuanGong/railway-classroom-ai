from sqlalchemy import text

from app.platform.db import create_database_engine


def test_sqlite_engine_can_execute_a_query(tmp_path):
    engine = create_database_engine(f"sqlite+pysqlite:///{tmp_path / 'test.db'}")
    with engine.connect() as connection:
        assert connection.execute(text("select 1")).scalar_one() == 1
