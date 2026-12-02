"""H5 tests: DB-backed in-app notification centre (SOS status, alerts, system notices, per-user read state)."""
from fastapi.testclient import TestClient

from app.main import app
from app.models.notification_models import NotificationCategory
from app.models.user_models import UserRole
from app.services.notifications.notification_service import NotificationService
from tests.auth_helpers import register_and_verify


def _make_role_headers(client: TestClient, role: UserRole, email: str) -> dict:
    _body, token = register_and_verify(client, email=email, name=f"Test {role.value}", role=role)
    return {"Authorization": f"Bearer {token}"}


def test_notification_centre_persists_across_service_restarts():
    client = TestClient(app)
    user_a, token_a = register_and_verify(client, email="h5-user-a@example.com", name="Arjun")
    user_b, token_b = register_and_verify(client, email="h5-user-b@example.com", name="Meera")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}
    admin_headers = _make_role_headers(client, UserRole.SUPER_ADMIN, "h5-admin@example.com")

    # 1. Admin publishes a global system notice
    sys_res = client.post(
        "/api/notifications/system",
        headers=admin_headers,
        json={
            "title": "Scheduled cyclone advisory sync",
            "message": "INCOIS bulletins now sync every 15 minutes.",
            "severity": "INFO",
            "action_link": "/alerts",
        },
    )
    assert sys_res.status_code == 201, sys_res.text
    sys_id = sys_res.json()["id"]

    # 2. User A triggers a coastal location alert (IMBL proximity)
    check_res = client.post(
        "/api/notifications/check",
        headers=headers_a,
        json={"lat": 23.28, "lon": 68.10},
    )
    assert check_res.status_code == 200, check_res.text

    # 3. Simulate a full server restart: brand-new NotificationService with empty in-memory dict
    fresh_service = NotificationService()
    assert fresh_service._notifications == {}

    res_a = fresh_service.get_notifications_for_user(user_a["user"]["id"])
    categories_a = {n.category for n in res_a.notifications}
    assert NotificationCategory.SYSTEM in categories_a
    assert NotificationCategory.GEOFENCE in categories_a
    assert res_a.unread_count >= 2

    # 4. User A marks the global system notice read; User B still sees it unread!
    marked = client.patch(f"/api/notifications/{sys_id}/read", headers=headers_a)
    assert marked.status_code == 200, marked.text
    assert marked.json()["is_read"] is True

    after_restart_a = NotificationService().get_notifications_for_user(user_a["user"]["id"])
    sys_for_a = next(n for n in after_restart_a.notifications if n.id == sys_id)
    assert sys_for_a.is_read is True

    after_restart_b = NotificationService().get_notifications_for_user(user_b["user"]["id"])
    sys_for_b = next(n for n in after_restart_b.notifications if n.id == sys_id)
    assert sys_for_b.is_read is False
    # User B must not see User A's private geofence alert
    assert all(n.user_id in ("global", user_b["user"]["id"]) for n in after_restart_b.notifications)

    # 5. User A marks all read -> unread_count becomes 0 durably; User B still has unread
    read_all = client.post("/api/notifications/read-all", headers=headers_a)
    assert read_all.status_code == 200
    assert read_all.json()["marked_read_count"] >= 1

    final_a = client.get("/api/notifications", headers=headers_a).json()
    assert final_a["unread_count"] == 0
    assert all(n["is_read"] for n in final_a["notifications"])

    final_b = client.get("/api/notifications", headers=headers_b).json()
    assert final_b["unread_count"] >= 1


def test_sos_creation_and_status_updates_notify_reporting_user():
    client = TestClient(app)
    fisher, fisher_token = register_and_verify(client, email="h5-fisher@example.com", name="Kiran")
    other, other_token = register_and_verify(client, email="h5-other@example.com", name="Other")
    fisher_headers = {"Authorization": f"Bearer {fisher_token}"}
    other_headers = {"Authorization": f"Bearer {other_token}"}
    officer_headers = _make_role_headers(client, UserRole.GOVERNMENT, "h5-officer@example.com")

    sos_res = client.post(
        "/api/emergency/sos",
        headers=fisher_headers,
        json={
            "lat": 18.922,
            "lon": 72.8347,
            "vessel_name": "FV Matsya Star",
            "crew_count": 3,
            "emergency_nature": "Engine Failure / Adrift at Sea",
            "location_source": "gps",
        },
    )
    assert sos_res.status_code == 201, sos_res.text
    sos_id = sos_res.json()["sos_id"]

    # Fisherman gets unread SOS recorded notification
    inbox = client.get("/api/notifications?category=SOS", headers=fisher_headers).json()
    assert inbox["unread_count"] == 1
    first_notif = inbox["notifications"][0]
    assert first_notif["category"] == "SOS"
    assert sos_id in first_notif["title"]
    assert first_notif["action_link"] == "/services"

    # Another user cannot mark fisherman's private SOS notification as read
    forbid = client.patch(f"/api/notifications/{first_notif['id']}/read", headers=other_headers)
    assert forbid.status_code == 404

    # Officer marks SOS RESPONDING and RESOLVED -> fisherman receives status notifications
    ack = client.patch(
        f"/api/emergency/sos/{sos_id}/status",
        headers=officer_headers,
        json={"status": "RESPONDING"},
    )
    assert ack.status_code == 200, ack.text

    resolved = client.patch(
        f"/api/emergency/sos/{sos_id}/status",
        headers=officer_headers,
        json={"status": "RESOLVED"},
    )
    assert resolved.status_code == 200, resolved.text

    inbox_after = client.get("/api/notifications?category=SOS", headers=fisher_headers).json()
    assert inbox_after["unread_count"] == 3
    titles = [n["title"] for n in inbox_after["notifications"]]
    assert any("responding" in t.lower() for t in titles)
    assert any("resolved" in t.lower() for t in titles)

    # Clean up verification across fresh NotificationService
    fresh = NotificationService().get_notifications_for_user(fisher["user"]["id"], category="SOS")
    assert fresh.unread_count == 3


def test_system_notice_endpoint_rejects_regular_user():
    client = TestClient(app)
    _user, token = register_and_verify(client, email="h5-regular@example.com", name="Regular")
    headers = {"Authorization": f"Bearer {token}"}
    res = client.post(
        "/api/notifications/system",
        headers=headers,
        json={"title": "Unauthorized notice", "message": "Should fail"},
    )
    assert res.status_code == 403
