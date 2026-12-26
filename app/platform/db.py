from collections.abc import Generator
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


def normalize_database_url(url: str) -> str:
    """把 Render 等平台提供的 PostgreSQL URL 转为 psycopg 3 驱动格式。"""

    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url.removeprefix("postgres://")
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url.removeprefix("postgresql://")
    return url


def create_database_engine(url: str):
    url = normalize_database_url(url)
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


# 确保公开问答模型注册到同一个 Alembic metadata。
from app.platform import public_models  # noqa: E402, F401
