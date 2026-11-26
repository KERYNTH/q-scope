"""Database engine and session management."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    """Return the shared SQLAlchemy engine."""
    return create_engine(get_settings().database_url, pool_pre_ping=True)


def get_database_session() -> Iterator[Session]:
    """FastAPI dependency yielding one session per request; always closed afterwards."""
    session_factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    with session_factory() as session:
        yield session
