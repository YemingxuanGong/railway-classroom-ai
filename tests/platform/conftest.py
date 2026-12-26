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
    Base.metadata.drop_all(engine)
