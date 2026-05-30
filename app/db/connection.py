from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session
from contextlib import contextmanager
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
