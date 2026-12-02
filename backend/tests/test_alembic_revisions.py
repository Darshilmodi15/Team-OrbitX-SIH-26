"""Guardrail tests for Alembic revision IDs and PostgreSQL VARCHAR(32) compatibility."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text


def _alembic_cfg(db_url: str | None = None) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    if db_url:
        cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def test_all_alembic_revision_ids_fit_postgres_varchar_32():
    """PostgreSQL alembic_version.version_num defaults to VARCHAR(32); prevent >32-char IDs."""
    script_dir = ScriptDirectory.from_config(_alembic_cfg())
    revisions = list(script_dir.walk_revisions())
    assert revisions, "Expected at least one Alembic revision"

    too_long = [
        (rev.revision, len(rev.revision))
        for rev in revisions
        if len(rev.revision) > 32
    ]
    assert too_long == [], f"Revision IDs exceed PostgreSQL VARCHAR(32): {too_long}"

    heads = script_dir.get_heads()
    assert len(heads) == 1, f"Expected a single Alembic head, got: {heads}"


def test_alembic_upgrades_cleanly_from_base_and_repairs_legacy_sqlite_0009_stamp(
    tmp_path: Path, monkeypatch
):
    db_file = tmp_path / "alembic_guard.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    cfg = _alembic_cfg(db_url)

    # 1. Fresh upgrade to head
    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    with engine.connect() as conn:
        current = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert current == "0012_notifications_outbox"
    assert len(current) <= 32

    # 2. Simulate an existing local SQLite DB stamped with the old 36-char 0009 ID
    command.downgrade(cfg, "0009_live_location_sos")
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE alembic_version "
                "SET version_num = '0009_live_location_and_sos_precision'"
            )
        )
    engine.dispose()

    # Upgrading again normalizes the legacy SQLite stamp and completes 0010 cleanly
    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    insp = inspect(engine)
    assert "user_feedback" in insp.get_table_names()
    with engine.connect() as conn:
        repaired = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert repaired == "0012_notifications_outbox"
    engine.dispose()
