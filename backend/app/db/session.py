"""
Database engine and session management for Matsya (powered by ORCA).
Supports PostgreSQL on production (Render/Supabase) and SQLite for local development/testing.
"""
import importlib
import os
import logging
import re
from contextlib import contextmanager
from typing import Any, Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

logger = logging.getLogger(__name__)

def is_neon_url(url: str) -> bool:
    return "neon.tech" in (url or "").lower()


def is_neon_pooled_url(url: str) -> bool:
    lowered = (url or "").lower()
    return is_neon_url(lowered) and ("-pooler." in lowered or "pooler." in lowered)


def normalize_database_url(raw_url: str) -> str:
    """Normalize a PostgreSQL or SQLite URL (postgres:// -> postgresql+psycopg://)."""
    url = (raw_url or "").strip().strip('"').strip("'").strip()
    if not url or url.lower() in ("none", "null", "undefined", "false", '""', "''"):
        db_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "orca_dev.db")
        return f"sqlite:///{db_path}"

    if not url.startswith(("sqlite://", "postgres://", "postgresql://", "postgresql+")):
        embedded_pg = re.search(r'(postgres(?:ql)?(?:\+[a-z0-9_]+)?://[^\s"\']+)', url)
        if embedded_pg:
            url = embedded_pg.group(1)

    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)

    if url.startswith("postgresql://") and not url.startswith("postgresql+"):
        try:
            importlib.import_module("psycopg")
            url = url.replace("postgresql://", "postgresql+psycopg://", 1)
        except ImportError:
            try:
                importlib.import_module("psycopg2")
                url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
            except ImportError:
                pass
    return url


def get_database_url() -> str:
    """
    Retrieves and normalizes DATABASE_URL from environment variables.
    Handles 'postgres://' -> 'postgresql://' conversion for modern SQLAlchemy on Render/Neon.
    Defaults to local SQLite if not configured.
    """
    url = normalize_database_url(os.getenv("DATABASE_URL", ""))

    # Safety check: ensure URL is parsable by SQLAlchemy
    try:
        from sqlalchemy.engine import make_url
        make_url(url)
    except Exception as exc:
        logger.warning("Malformed DATABASE_URL detected (%s).", type(exc).__name__)
        env_name = (os.getenv("APP_ENV") or os.getenv("ENVIRONMENT", "")).lower()
        if env_name in {"production", "prod"}:
            raise RuntimeError("Malformed DATABASE_URL in production.") from exc
        db_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "orca_dev.db")
        return f"sqlite:///{db_path}"

    return url


def _bounded_env_int(name: str, default: int, *, minimum: int, maximum: int) -> int:
    try:
        val = int(os.getenv(name, str(default)).strip())
        return max(minimum, min(maximum, val))
    except (ValueError, AttributeError):
        return default


def build_engine_options(url: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build dialect-appropriate (connect_args, engine_kwargs) tuned for Neon PgBouncer or SQLite (I5)."""
    c_args: dict[str, Any] = {}
    e_kwargs: dict[str, Any] = {"echo": False}

    if url.startswith("sqlite"):
        c_args["check_same_thread"] = False
        c_args["timeout"] = 30
        if url.endswith(":memory:"):
            e_kwargs["poolclass"] = StaticPool
        return c_args, e_kwargs

    # PostgreSQL / Neon pooled production settings:
    # - Small steady pool (5 + 5 overflow) fits Render free-tier RAM and Neon PgBouncer cleanly
    # - pool_recycle=240s (< Neon's 5-min auto-suspend) + pool_pre_ping=True avoids stale socket errors
    # - prepare_threshold=None prevents PgBouncer transaction-pooling DuplicatePreparedStatement errors in psycopg3
    pool_size = _bounded_env_int("DB_POOL_SIZE", 5, minimum=1, maximum=30)
    max_overflow = _bounded_env_int("DB_MAX_OVERFLOW", 5, minimum=0, maximum=30)
    pool_recycle = _bounded_env_int("DB_POOL_RECYCLE", 240, minimum=30, maximum=3600)
    pool_timeout = _bounded_env_int("DB_POOL_TIMEOUT", 15, minimum=5, maximum=60)
    connect_timeout = _bounded_env_int("DB_CONNECT_TIMEOUT", 10, minimum=3, maximum=30)

    c_args["connect_timeout"] = connect_timeout
    if is_neon_url(url):
        if "sslmode=" not in url.lower():
            c_args["sslmode"] = "require"
        if is_neon_pooled_url(url):
            if url.startswith("postgresql+psycopg://"):
                c_args["prepare_threshold"] = None
        else:
            logger.warning(
                "Neon DATABASE_URL does not appear to use a pooled (-pooler) hostname. "
                "Switch DATABASE_URL to the Neon Pooled connection string for runtime stability "
                "(and optionally put the direct URL in DIRECT_DATABASE_URL for Alembic migrations)."
            )

    e_kwargs.update({
        "pool_pre_ping": True,
        "pool_size": pool_size,
        "max_overflow": max_overflow,
        "pool_recycle": pool_recycle,
        "pool_timeout": pool_timeout,
    })
    return c_args, e_kwargs


DATABASE_URL = get_database_url()
connect_args, engine_kwargs = build_engine_options(DATABASE_URL)

def configure_sqlite_connection(
    dbapi_conn,
    _connection_record=None,
    *,
    enable_wal: bool = True,
) -> None:
    """Configure SQLite WAL journal mode and busy timeout to prevent write-lock errors."""
    cursor = dbapi_conn.cursor()
    try:
        if enable_wal:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=30000")
    finally:
        cursor.close()


engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    **engine_kwargs,
)

if DATABASE_URL.startswith("sqlite"):
    _sqlite_enable_wal = not DATABASE_URL.endswith(":memory:")

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_conn, connection_record):
        configure_sqlite_connection(dbapi_conn, connection_record, enable_wal=_sqlite_enable_wal)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    """FastAPI Dependency for database session lifecycle."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def get_db_context() -> Generator[Session, None, None]:
    """Context manager for standalone scripts, background workers, and seeders."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    """Creates all registered SQLAlchemy tables if they do not already exist."""
    from sqlalchemy import inspect, text
    from app.db.base import Base
    import app.db.models  # Ensure all models are imported into metadata
    Base.metadata.create_all(bind=engine)
    try:
        cols = {col["name"] for col in inspect(engine).get_columns("user_preferences")}
        if "vessel_class" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE user_preferences ADD COLUMN vessel_class VARCHAR(40)"))
    except Exception as exc:
        logger.warning("Column verification note on user_preferences: %s", type(exc).__name__)
    try:
        user_cols = {col["name"] for col in inspect(engine).get_columns("users")}
        with engine.begin() as conn:
            if "email_verified" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN email_verified BOOLEAN NOT NULL DEFAULT 0"))
            if "email_verified_at" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN email_verified_at DATETIME"))
            if "phone_verified" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN phone_verified BOOLEAN NOT NULL DEFAULT 0"))
    except Exception as exc:
        logger.warning("Column verification note on users: %s", type(exc).__name__)
    try:
        sos_cols = {col["name"] for col in inspect(engine).get_columns("sos_requests")}
        with engine.begin() as conn:
            if "accuracy_m" not in sos_cols:
                conn.execute(text("ALTER TABLE sos_requests ADD COLUMN accuracy_m FLOAT"))
            if "reporter_name" not in sos_cols:
                conn.execute(text("ALTER TABLE sos_requests ADD COLUMN reporter_name VARCHAR(255)"))
            if "location_timestamp" not in sos_cols:
                conn.execute(text("ALTER TABLE sos_requests ADD COLUMN location_timestamp DATETIME"))
            if "contact_phone_verified" not in sos_cols:
                conn.execute(text("ALTER TABLE sos_requests ADD COLUMN contact_phone_verified BOOLEAN NOT NULL DEFAULT 0"))
    except Exception as exc:
        logger.warning("Column verification note on sos_requests: %s", type(exc).__name__)
    logger.info("Initialized database schema and tables.")
