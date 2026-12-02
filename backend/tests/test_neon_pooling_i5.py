"""I5 tests: Neon pooled connection string, pool sizing, PgBouncer safety, and Alembic DIRECT_DATABASE_URL."""
import logging

from app.db.session import (
    build_engine_options,
    is_neon_pooled_url,
    is_neon_url,
    normalize_database_url,
)


def test_neon_pooled_engine_options_use_sensible_pool_and_pgbouncer_settings(monkeypatch):
    monkeypatch.delenv("DB_POOL_SIZE", raising=False)
    monkeypatch.delenv("DB_MAX_OVERFLOW", raising=False)
    monkeypatch.delenv("DB_POOL_RECYCLE", raising=False)

    raw = "postgresql://user:pass@ep-cool-sea-1234-pooler.ap-southeast-1.aws.neon.tech/neondb"
    normalized = normalize_database_url(raw)
    assert is_neon_url(normalized) is True
    assert is_neon_pooled_url(normalized) is True

    connect_args, engine_kwargs = build_engine_options(normalized)
    assert engine_kwargs["pool_pre_ping"] is True
    assert engine_kwargs["pool_size"] == 5
    assert engine_kwargs["max_overflow"] == 5
    assert engine_kwargs["pool_recycle"] == 240
    assert engine_kwargs["pool_timeout"] == 15
    assert connect_args["connect_timeout"] == 10
    assert connect_args["sslmode"] == "require"
    if normalized.startswith("postgresql+psycopg://"):
        assert connect_args["prepare_threshold"] is None


def test_direct_neon_url_logs_pooler_warning(caplog):
    raw = "postgresql+psycopg://user:pass@ep-cool-sea-1234.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
    assert is_neon_url(raw) is True
    assert is_neon_pooled_url(raw) is False

    with caplog.at_level(logging.WARNING):
        connect_args, engine_kwargs = build_engine_options(raw)
    assert "pooled (-pooler)" in caplog.text
    assert "sslmode" not in connect_args  # already in URL
    assert engine_kwargs["pool_size"] == 5


def test_pool_env_overrides_are_respected_and_clamped(monkeypatch):
    monkeypatch.setenv("DB_POOL_SIZE", "8")
    monkeypatch.setenv("DB_MAX_OVERFLOW", "4")
    monkeypatch.setenv("DB_POOL_RECYCLE", "180")
    url = "postgresql+psycopg://u:p@ep-test-pooler.us-east-1.aws.neon.tech/neondb?sslmode=require"
    _, engine_kwargs = build_engine_options(url)
    assert engine_kwargs["pool_size"] == 8
    assert engine_kwargs["max_overflow"] == 4
    assert engine_kwargs["pool_recycle"] == 180
