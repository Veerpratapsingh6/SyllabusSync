from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Declarative base for all SQLAlchemy ORM models (added in Phase 1)."""


def _build_engine() -> Engine:
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        future=True,
    )


engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_and_pgvector() -> dict[str, Any]:
    """Verify live PostgreSQL connectivity and pgvector extension availability."""
    try:
        with engine.connect() as connection:
            pg_version = connection.execute(text("SHOW server_version")).scalar_one()
            ext_row = connection.execute(
                text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
            ).first()
            pgvector_installed = ext_row is not None
            pgvector_version = ext_row[0] if ext_row is not None else None
            return {
                "database_connected": True,
                "postgres_version": str(pg_version),
                "pgvector_enabled": pgvector_installed,
                "pgvector_version": str(pgvector_version) if pgvector_version else None,
                "error": None,
            }
    except SQLAlchemyError as exc:
        return {
            "database_connected": False,
            "postgres_version": None,
            "pgvector_enabled": False,
            "pgvector_version": None,
            "error": type(exc).__name__,
        }
