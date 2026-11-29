"""Tests for Part C2: Explicit-consent live location sharing track storage with expiry and Alembic migration 0009."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from app.db.models import LiveLocationTrack
from app.db.session import get_db_context
from app.main import app
from tests.auth_helpers import authenticate_client


def test_live_location_requires_explicit_consent():
    client = authenticate_client(TestClient(app))
    res = client.post(
        "/api/location/live/start",
        json={"consent_confirmed": False, "lat": 20.901234, "lon": 70.371234},
    )
    assert res.status_code == 400
    assert res.json()["detail"] == "LIVE_CONSENT_REQUIRED"


def test_live_location_start_update_current_and_stop_lifecycle():
    client = authenticate_client(TestClient(app))

    # Start session with explicit consent
    start = client.post(
        "/api/location/live/start",
        json={
            "consent_confirmed": True,
            "lat": 20.901234,
            "lon": 70.371234,
            "accuracy_m": 12.5,
            "speed_mps": 3.4,
            "heading_deg": 215,
            "duration_minutes": 60,
        },
    )
    assert start.status_code == 201, start.text
    start_data = start.json()
    assert start_data["is_active"] is True
    assert start_data["session_id"].startswith("LIVE-")
    assert start_data["point_count"] == 1
    assert start_data["latest_point"]["lat"] == 20.901234
    assert start_data["latest_point"]["accuracy_m"] == 12.5
    session_id = start_data["session_id"]

    # Append periodic track point
    upd = client.post(
        "/api/location/live/update",
        json={
            "session_id": session_id,
            "lat": 20.904567,
            "lon": 70.368901,
            "accuracy_m": 9.0,
            "speed_mps": 4.1,
            "heading_deg": 220,
        },
    )
    assert upd.status_code == 200, upd.text
    upd_data = upd.json()
    assert upd_data["point_count"] == 2
    assert len(upd_data["trail"]) == 2
    assert upd_data["latest_point"]["lat"] == 20.904567

    # Another user cannot read or update this live track
    other = authenticate_client(TestClient(app))
    assert other.get("/api/location/live/current").json()["is_active"] is False
    assert (
        other.post(
            "/api/location/live/update",
            json={"session_id": session_id, "lat": 20.91, "lon": 70.36},
        ).status_code
        == 404
    )

    # Owner reads active track
    current = client.get("/api/location/live/current")
    assert current.status_code == 200
    cur_data = current.json()
    assert cur_data["is_active"] is True
    assert cur_data["session_id"] == session_id
    assert cur_data["point_count"] == 2

    # Stop sharing
    stop = client.post("/api/location/live/stop", json={"session_id": session_id})
    assert stop.status_code == 200
    assert stop.json()["stopped"] is True
    assert client.get("/api/location/live/current").json()["is_active"] is False


def test_live_location_session_auto_expires():
    client = authenticate_client(TestClient(app))
    start = client.post(
        "/api/location/live/start",
        json={"consent_confirmed": True, "lat": 18.922, "lon": 72.8347, "duration_minutes": 30},
    )
    assert start.status_code == 201
    session_id = start.json()["session_id"]

    # Force expiry in DB
    past = datetime.now(timezone.utc) - timedelta(minutes=5)
    with get_db_context() as db:
        db.query(LiveLocationTrack).filter(LiveLocationTrack.session_id == session_id).update(
            {"expires_at": past}, synchronize_session=False
        )

    # Update rejects with 410 GONE and auto-deactivates
    upd = client.post(
        "/api/location/live/update",
        json={"session_id": session_id, "lat": 18.925, "lon": 72.831},
    )
    assert upd.status_code == 410
    assert upd.json()["detail"] == "LIVE_SESSION_EXPIRED"
    assert client.get("/api/location/live/current").json()["is_active"] is False


def test_alembic_0009_migration_upgrade_and_downgrade(tmp_path, monkeypatch):
    db_file = tmp_path / "alembic_0009_test.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    backend_dir = Path(__file__).resolve().parent.parent
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))

    command.upgrade(cfg, "head")
    eng = create_engine(db_url)
    try:
        insp = inspect(eng)
        assert "live_location_tracks" in insp.get_table_names()
        sos_cols = {c["name"] for c in insp.get_columns("sos_requests")}
        assert {"accuracy_m", "reporter_name", "location_timestamp", "contact_phone_verified"}.issubset(sos_cols)
    finally:
        eng.dispose()

    command.downgrade(cfg, "0008_email_otp_verification")
    eng2 = create_engine(db_url)
    try:
        insp_after = inspect(eng2)
        assert "live_location_tracks" not in insp_after.get_table_names()
        sos_cols_after = {c["name"] for c in insp_after.get_columns("sos_requests")}
        assert "accuracy_m" not in sos_cols_after
        assert "reporter_name" not in sos_cols_after
    finally:
        eng2.dispose()
