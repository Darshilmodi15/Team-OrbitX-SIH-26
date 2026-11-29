"""Comprehensive RBAC matrix & portal login rate-limit tests for D3."""
from fastapi.testclient import TestClient

from app.main import app
from app.models.user_models import UserRole
from app.services.rate_limit import rate_limiter
from tests.auth_helpers import register_and_verify


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_full_admin_and_officer_api_rbac_matrix():
    """Tests logged out, USER, GOVERNMENT, and SUPER_ADMIN against every portal endpoint."""
    client = TestClient(app)

    user_body, user_token = register_and_verify(client, name="Normal Fisher", role=UserRole.USER)
    _, officer_token = register_and_verify(client, name="Coastal Officer", role=UserRole.GOVERNMENT)
    _, admin_token = register_and_verify(client, name="Platform Admin", role=UserRole.SUPER_ADMIN)

    # Seed one active SOS incident from the normal fisher so officer/admin triage endpoints have a real target
    sos_res = client.post(
        "/api/emergency/sos",
        headers=_auth_header(user_token),
        json={
            "lat": 20.9,
            "lon": 70.37,
            "emergency_nature": "Engine Failure / Adrift at Sea",
            "location_source": "gps",
            "notes": "Test distress beacon",
        },
    )
    assert sos_res.status_code == 201, sos_res.text
    sos_id = sos_res.json()["sos_id"]

    target_uid = user_body["user"]["id"]
    announcement_payload = {
        "title": "High Swell Advisory",
        "issuing_authority": "Gujarat Fisheries Dept",
        "state_or_national": "Gujarat",
        "summary": "Swell waves above 2.5m expected along Saurashtra coast.",
        "full_text": "All small fishing craft should return to harbor before sunset until swell subsides.",
        "is_urgent": True,
    }

    identities = {
        "logged_out": {},
        "user": _auth_header(user_token),
        "officer": _auth_header(officer_token),
        "admin": _auth_header(admin_token),
    }

    # 1. Admin-only APIs: logged_out=401, user=403, officer=403, admin=200
    admin_only_endpoints = [
        ("GET", "/api/admin/overview", None),
        ("GET", "/api/admin/system-health", None),
        ("GET", "/api/admin/users", None),
        ("GET", "/api/bhashini/status", None),
        ("PATCH", f"/api/admin/users/{target_uid}/role", {"role": "USER"}),
    ]
    for method, path, body in admin_only_endpoints:
        for actor, headers in identities.items():
            resp = client.request(method, path, headers=headers, json=body)
            expected = 401 if actor == "logged_out" else (200 if actor == "admin" else 403)
            assert resp.status_code == expected, f"{method} {path} as {actor}: got {resp.status_code}, expected {expected}"
            if expected in (401, 403):
                # Never return sensitive admin payloads on denial
                payload = resp.json()
                assert "services" not in payload
                assert "total_users" not in payload
                assert target_uid not in str(payload)

    # 2. Officer-only portal gate API: logged_out=401, user=403, officer=200, admin=403
    for actor, headers in identities.items():
        resp = client.get("/api/officer/overview", headers=headers)
        expected = 401 if actor == "logged_out" else (200 if actor == "officer" else 403)
        assert resp.status_code == expected, f"GET /api/officer/overview as {actor}: got {resp.status_code}"
        if expected in (401, 403):
            assert "active_sos_count" not in resp.json()
        else:
            assert resp.json()["portal"] == "officer"
            assert resp.json()["active_sos_count"] >= 1

    # 3. Shared Officer + Admin operational APIs: logged_out=401, user=403, officer=200/201, admin=200/201
    shared_ops = [
        ("GET", "/api/emergency/sos/active", None, 200),
        ("PATCH", f"/api/emergency/sos/{sos_id}/status", {"status": "RESPONDING"}, 200),
        ("POST", "/api/government/announcements", announcement_payload, 201),
    ]
    for method, path, body, ok_status in shared_ops:
        for actor, headers in identities.items():
            resp = client.request(method, path, headers=headers, json=body)
            expected = 401 if actor == "logged_out" else (403 if actor == "user" else ok_status)
            assert resp.status_code == expected, f"{method} {path} as {actor}: got {resp.status_code}, expected {expected}"
            if expected in (401, 403):
                assert sos_id not in resp.text

    # Verify admin overview & health carry latest B1/B2/email telemetry without secrets
    overview = client.get("/api/admin/overview", headers=_auth_header(admin_token)).json()
    assert overview["total_users"] >= 3
    assert overview["verified_email_users"] >= 3
    assert overview["unverified_phone_users"] >= 3
    assert overview["active_announcements_count"] >= 2

    health = client.get("/api/admin/system-health", headers=_auth_header(admin_token)).json()
    service_ids = {svc["service_id"] for svc in health["services"]}
    assert "email_delivery" in service_ids
    assert "database" in service_ids


def test_portal_login_rejects_normal_users_and_rate_limits_brute_force():
    rate_limiter.clear()
    client = TestClient(app)

    user_body, _ = register_and_verify(client, name="Regular User", password="UserPass!2026", role=UserRole.USER)
    admin_body, _ = register_and_verify(client, name="Portal Admin", password="AdminPass!2026", role=UserRole.SUPER_ADMIN)

    # Normal user cannot authenticate via /api/auth/portal-login
    blocked_user = client.post(
        "/api/auth/portal-login",
        json={"email_or_phone": user_body["user"]["email"], "password": "UserPass!2026"},
        headers={"X-Forwarded-For": "198.51.100.10"},
    )
    assert blocked_user.status_code == 403
    assert "access_token" not in blocked_user.text

    # Admin succeeds via /api/auth/portal-login
    ok_admin = client.post(
        "/api/auth/portal-login",
        json={"email_or_phone": admin_body["user"]["email"], "password": "AdminPass!2026"},
        headers={"X-Forwarded-For": "198.51.100.11"},
    )
    assert ok_admin.status_code == 200
    assert ok_admin.json()["user"]["role"] == "SUPER_ADMIN"

    # Brute-forcing /api/auth/portal-login hits 429 after 5 requests from same IP
    for _ in range(5):
        r = client.post(
            "/api/auth/portal-login",
            json={"email_or_phone": "probe-admin@matsya.app", "password": "wrong"},
            headers={"X-Forwarded-For": "203.0.113.77"},
        )
        assert r.status_code == 401
    r_locked = client.post(
        "/api/auth/portal-login",
        json={"email_or_phone": "probe-admin@matsya.app", "password": "wrong"},
        headers={"X-Forwarded-For": "203.0.113.77"},
    )
    assert r_locked.status_code == 429

    # Standard /api/auth/login also locks out repeated bad passwords after 5 failures
    for _ in range(5):
        r = client.post(
            "/api/auth/login",
            json={"email_or_phone": admin_body["user"]["email"], "password": "wrong-password"},
            headers={"X-Forwarded-For": "192.0.2.44"},
        )
        assert r.status_code == 401
    r_login_locked = client.post(
        "/api/auth/login",
        json={"email_or_phone": admin_body["user"]["email"], "password": "wrong-password"},
        headers={"X-Forwarded-For": "192.0.2.44"},
    )
    assert r_login_locked.status_code == 429
    rate_limiter.clear()
