from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session
from contextlib import contextmanager
from typing import Optional
from app.config import get_settings

settings = get_settings()

engine = create_engine(
    settings.mysql_url,
    pool_size=5,
    max_overflow=10,
    pool_pre_ping=True,
    pool_recycle=3600,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


@contextmanager
def get_db_session() -> Session:
    """Context manager for DB sessions."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def execute_query(sql: str, params: dict = None) -> list[dict]:
    """Run a raw SELECT and return list of row dicts."""
    with get_db_session() as session:
        result = session.execute(text(sql), params or {})
        columns = result.keys()
        return [dict(zip(columns, row)) for row in result.fetchall()]


def execute_write(sql: str, params: dict = None) -> Optional[int]:
    """Run an INSERT/UPDATE/DELETE, commit, and return a useful id/count.

    - INSERT → trả `lastrowid` (id bản ghi vừa tạo).
    - UPDATE/DELETE → trả `rowcount` (số dòng bị ảnh hưởng).
    """
    with get_db_session() as session:
        result = session.execute(text(sql), params or {})
        session.commit()
        return result.lastrowid or result.rowcount
