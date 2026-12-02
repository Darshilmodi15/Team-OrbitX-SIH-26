"""Tests for H3: Admin operational alerts sent to ADMIN_NOTIFY_EMAIL from alerts@matsya.app."""
from __future__ import annotations

import re
import uuid

from fastapi.testclient import TestClient

from app.db.models import EmailOutbox
from app.db.session import SessionLocal
from app.main import app
from app.models.user_models import UserRole
from app.services.email import EmailDelivery
from app.services.notifications.admin_alerts import (
    DEFAULT_ADMIN_ALERT_FROM,
    enqueue_admin_daily_login_digest,
    record_server_error_and_check_spike,
    reset_error_spike_tracker,
)
from app.services.notifications.outbox import process_outbox_batch
from tests.auth_helpers import register_and_verify


class _CaptureTransport:
    def __init__(self):
        self.sent: list[dict] = []

    def send(
        self,
        to_address: str,
        subject: str,
        body: str,
        html_body: str | None = None,
        reply_to: str | None = None,
        from_address: str | None = None,
    ) -> EmailDelivery:
        self.sent.append(
            {
                "to": to_address,
                "subject": subject,
                "body": body,
                "from": from_address,
            }
        )
        return EmailDelivery("sent", provider="test")


def test_h3_admin_alerts_signup_login_modes_portal_sos_feedback_and_error_spike(monkeypatch):
    admin_inbox = "ops-alerts@matsya.app"
    transport = _CaptureTransport()
    monkeypatch.setenv("ADMIN_NOTIFY_EMAIL", admin_inbox)
    monkeypatch.setenv("ADMIN_LOGIN_ALERTS", "all")
    monkeypatch.setattr("app.services.email.is_email_configured", lambda: True)
    monkeypatch.setattr("app.services.email.get_email_transport", lambda: transport)
    reset_error_spike_tracker()

    db = SessionLocal()
    try:
        db.query(EmailOutbox).delete()
        db.commit()
    finally:
        db.close()

    client = TestClient(app)
    email = f"h3-user-{uuid.uuid4().hex[:8]}@example.com"
    secret_pwd = "MySuperSecretPwd!2026"

    # 1. Signup triggers admin alert from alerts@matsya.app with zero passwords/OTPs
    reg = client.post(
        "/api/auth/register",
        json={
            "name": "Dev Fisher",
            "email": email,
            "mobile_number": f"+9197{uuid.uuid4().int % 10**8:08d}",
            "password": secret_pwd,
        },
    )
    assert reg.status_code == 202
    admin_signups = [m for m in transport.sent if m["to"] == admin_inbox and "[Matsya Signup]" in m["subject"]]
    assert len(admin_signups) == 1
    assert admin_signups[0]["from"] == DEFAULT_ADMIN_ALERT_FROM
    assert secret_pwd not in admin_signups[0]["body"]

    # Extract OTP from user email and verify
    user_otp_msg = [m for m in transport.sent if m["to"] == email][0]["body"]
    otp_code = re.search(r"\b(\d{6})\b", user_otp_msg).group(1)
    assert otp_code not in admin_signups[0]["body"]
    assert client.post("/api/auth/verify-email", json={"email": email, "code": otp_code}).status_code == 200

    # 2. User login in mode=all sends admin login alert with device & approx place
    res_login = client.post(
        "/api/auth/login",
        json={"email_or_phone": email, "password": secret_pwd},
        headers={"User-Agent": "Mozilla/5.0 Chrome/128.0 macOS", "cf-ipcity": "Kochi", "cf-ipcountry": "IN"},
    )
    assert res_login.status_code == 200
    token = res_login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    login_alerts = [m for m in transport.sent if m["to"] == admin_inbox and "[Matsya Login]" in m["subject"]]
    assert len(login_alerts) == 1
    assert "Kochi, IN" in login_alerts[0]["body"]
    assert secret_pwd not in login_alerts[0]["body"]

    # Mode=first_login_only suppresses subsequent login alert for existing user
    monkeypatch.setenv("ADMIN_LOGIN_ALERTS", "first_login_only")
    before = len(login_alerts)
    assert client.post("/api/auth/login", json={"email_or_phone": email, "password": secret_pwd}).status_code == 200
    assert len([m for m in transport.sent if m["to"] == admin_inbox and "[Matsya Login]" in m["subject"]]) == before

    # Mode=daily_digest summarizes logins in one digest
    monkeypatch.setenv("ADMIN_LOGIN_ALERTS", "daily_digest")
    db = SessionLocal()
    try:
        enqueue_admin_daily_login_digest(db)
        process_outbox_batch(db, transport=transport)
    finally:
        db.close()
    digests = [m for m in transport.sent if m["to"] == admin_inbox and "[Matsya Daily Login Digest]" in m["subject"]]
    assert len(digests) == 1

    # 3. Officer portal login ALWAYS alerts even when ADMIN_LOGIN_ALERTS=daily_digest
    off_email = f"officer-h3-{uuid.uuid4().hex[:8]}@matsya.app"
    off_pwd = "OfficerPass!2026"
    register_and_verify(client, email=off_email, password=off_pwd, role=UserRole.GOVERNMENT)
    portal_res = client.post("/api/auth/portal-login", json={"email_or_phone": off_email, "password": off_pwd})
    assert portal_res.status_code == 200
    portal_alerts = [m for m in transport.sent if m["to"] == admin_inbox and "[Matsya Portal Login]" in m["subject"]]
    assert len(portal_alerts) == 1
    assert off_pwd not in portal_alerts[0]["body"]

    # 4. SOS triggers instant highest-priority admin alert (priority=1)
    sos_res = client.post(
        "/api/emergency/sos",
        headers=headers,
        json={
            "lat": 18.922,
            "lon": 72.8347,
            "accuracy_m": 15,
            "vessel_name": "FV AlertTest",
            "crew_count": 3,
            "emergency_nature": "Engine Failure / Adrift at Sea",
            "location_source": "gps",
        },
    )
    assert sos_res.status_code == 201
    sos_alerts = [m for m in transport.sent if m["to"] == admin_inbox and "[URGENT SOS]" in m["subject"]]
    assert len(sos_alerts) == 1
    assert "FV AlertTest" in sos_alerts[0]["body"]

    # 5. Feedback triggers full-message admin alert
    fb_res = client.post(
        "/api/feedback",
        headers=headers,
        json={"rating": 4, "message": "Admin alert feedback payload check."},
    )
    assert fb_res.status_code == 201
    fb_alerts = [m for m in transport.sent if m["to"] == admin_inbox and "[Matsya Feedback]" in m["subject"]]
    assert len(fb_alerts) == 1
    assert "Admin alert feedback payload check." in fb_alerts[0]["body"]

    # 6. Error spike triggers admin alert once threshold is reached
    monkeypatch.setenv("ADMIN_ERROR_SPIKE_THRESHOLD", "3")
    db = SessionLocal()
    try:
        assert record_server_error_and_check_spike(db, path="/api/chat", error_class="RuntimeError") is False
        assert record_server_error_and_check_spike(db, path="/api/chat", error_class="RuntimeError") is False
        assert record_server_error_and_check_spike(db, path="/api/chat", error_class="RuntimeError") is True
        process_outbox_batch(db, transport=transport)
    finally:
        db.close()
    spike_alerts = [m for m in transport.sent if m["to"] == admin_inbox and "[Matsya Error Spike]" in m["subject"]]
    assert len(spike_alerts) == 1
    assert "/api/chat" in spike_alerts[0]["body"]
