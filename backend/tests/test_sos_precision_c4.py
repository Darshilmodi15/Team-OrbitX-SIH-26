"""Tests for Part C4: Precise SOS coordinates, accuracy, timestamp, reporter name/phone in Officer Portal."""
from fastapi.testclient import TestClient

from app.db.models import SOSRequest
from app.db.session import get_db_context
from app.main import app
from app.models.user_models import UserRole
from tests.auth_helpers import authenticate_client


def test_sos_records_precise_coordinates_accuracy_timestamp_name_and_phone_for_officer():
    fisher = authenticate_client(TestClient(app), UserRole.USER)
    fix_ts = "2026-12-02T09:15:30+00:00"

    res = fisher.post(
        "/api/emergency/sos",
        json={
            "lat": 20.901234,
            "lon": 70.371234,
            "accuracy_m": 11.5,
            "location_timestamp": fix_ts,
            "location_source": "gps",
            "location_name": "Veraval",
            "notes": "Engine stalled 8 NM offshore",
        },
    )
    assert res.status_code == 201, res.text
    created = res.json()
    sos_id = created["sos_id"]
    assert "20.901234, 70.371234" in created["mayday_message"]
    assert "+/-12 M" in created["mayday_message"]

    # Verify DB columns were persisted directly on sos_requests
    with get_db_context() as db:
        row = db.query(SOSRequest).filter(SOSRequest.id == sos_id).first()
        assert row is not None
        assert row.latitude == 20.901234
        assert row.longitude == 70.371234
        assert row.accuracy_m == 11.5
        assert row.reporter_name is not None and len(row.reporter_name) > 0
        assert row.location_timestamp is not None
        assert row.contact_phone_verified is False

    # Officer portal receives all precise telemetry fields intact
    officer = authenticate_client(TestClient(app), UserRole.GOVERNMENT)
    active = officer.get("/api/emergency/sos/active")
    assert active.status_code == 200
    record = next(item for item in active.json() if item["sos_id"] == sos_id)
    tel = record["recorded_telemetry"]
    assert tel["lat"] == 20.901234
    assert tel["lon"] == 70.371234
    assert tel["accuracy_m"] == 11.5
    assert tel["location_timestamp"] == fix_ts
    assert tel["location_source"] == "gps"
    assert tel["location_name"] == "Veraval"
    assert tel["reporter_name"] == row.reporter_name
    assert tel["contact_phone_verified"] is False


def test_sos_preserves_explicit_reporter_name_and_contact_phone():
    fisher = authenticate_client(TestClient(app), UserRole.USER)
    res = fisher.post(
        "/api/emergency/sos",
        json={
            "lat": 18.921987,
            "lon": 72.834654,
            "accuracy_m": 18.0,
            "location_source": "gps",
            "location_name": "Mumbai",
            "reporter_name": "Captain Harish Patel",
            "contact_phone": "+919820012345",
            "notes": "Steering failure",
        },
    )
    assert res.status_code == 201, res.text
    tel = res.json()["recorded_telemetry"]
    assert tel["reporter_name"] == "Captain Harish Patel"
    assert tel["contact_phone"] == "+919820012345"
    assert tel["contact_phone_verified"] is False
    assert tel["accuracy_m"] == 18.0
