"""SQLAlchemy 2.0 database engine, session factory, and Base class."""

import time
from typing import Any, Dict, Generator, Optional

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Base declarative class for all ORM models."""


def _build_engine(database_url: str) -> Engine:
    connect_args: dict[str, Any] = {}
    engine_kwargs: dict[str, Any] = {
        "pool_pre_ping": True,
        "future": True,
    }
    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    else:
        # Recycle pooled connections every 5 minutes for serverless PostgreSQL (e.g. Neon)
        engine_kwargs["pool_recycle"] = 300

    engine = create_engine(
        database_url,
        connect_args=connect_args,
        **engine_kwargs,
    )

    if database_url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


settings = get_settings()
settings.ensure_local_dirs()
engine = _build_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session with automatic rollback on exception."""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def check_database_connection(db: Optional[Session] = None) -> Dict[str, Any]:
    """Run a read-only SELECT 1 connectivity check against the configured database."""
    t0 = time.perf_counter()
    owns_session = db is None
    session = db or SessionLocal()
    try:
        session.execute(text("SELECT 1"))
        bind = session.get_bind()
        dialect = bind.dialect.name if bind is not None else "unknown"
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "connected": True,
            "dialect": dialect,
            "latency_ms": latency_ms,
        }
    finally:
        if owns_session:
            session.close()
