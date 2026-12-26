from collections.abc import Generator
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


def create_database_engine(url: str):
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


def create_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+pysqlite:///./data/platform.db")
ENGINE = create_database_engine(DATABASE_URL)
SessionLocal = create_session_factory(ENGINE)


def get_session() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session
