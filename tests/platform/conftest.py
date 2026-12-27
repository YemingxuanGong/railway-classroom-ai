import pytest
from sqlalchemy.orm import sessionmaker

from app.platform.db import Base, create_database_engine


@pytest.fixture
def db_session(tmp_path):
    engine = create_database_engine(f"sqlite+pysqlite:///{tmp_path / 'platform.db'}")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as session:
        yield session
    # SQLite 不允许按任意顺序删除带循环外键的表；每个测试使用独立临时库，
    # 关闭连接后由 pytest 清理目录即可。
    engine.dispose()
