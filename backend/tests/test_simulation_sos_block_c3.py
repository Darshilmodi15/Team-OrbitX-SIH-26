"""Backend defense-in-depth test for Part C3: SOS recording strictly blocked in simulation mode."""
from fastapi.testclient import TestClient

from app.db.models import SOSRequest
from app.db.session import get_db_context
from app.main import app
from tests.auth_helpers import authenticate_client


def test_sos_broadcast_rejected_when_is_simulation_true():
    client = authenticate_client(TestClient(app))
    with get_db_context() as db:
        before_count = db.query(SOSRequest).count()

    res = client.post(
        "/api/emergency/sos",
        json={
            "lat": 20.8845,
            "lon": 70.3518,
            "location_source": "gps",
            "location_name": "Veraval",
            "notes": "Simulated boat test",
            "is_simulation": True,
        },
    )
    assert res.status_code == 403
    assert res.json()["detail"] == "SOS_DISABLED_IN_SIMULATION"

    with get_db_context() as db:
        after_count = db.query(SOSRequest).count()
    assert after_count == before_count
