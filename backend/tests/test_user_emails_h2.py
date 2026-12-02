"""Tests for H2: Localized Matsya-branded user emails across all 8 lifecycle and safety events."""
from __future__ import annotations

import re
import uuid

from fastapi.testclient import TestClient

from app.db.models import EmailOutbox
from app.db.session import SessionLocal
from app.main import app
from app.services.email import EmailDelivery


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
                "html": html_body,
                "reply_to": reply_to,
                "from": from_address,
            }
        )
        return EmailDelivery("sent", provider="test")


def test_h2_all_eight_localized_user_emails_end_to_end(monkeypatch):
    transport = _CaptureTransport()
    monkeypatch.setattr("app.services.email.is_email_configured", lambda: True)
    monkeypatch.setattr("app.services.email.get_email_transport", lambda: transport)
    monkeypatch.delenv("ADMIN_NOTIFY_EMAIL", raising=False)

    db = SessionLocal()
    try:
        db.query(EmailOutbox).delete()
        db.commit()
    finally:
        db.close()

    client = TestClient(app)
    email = f"h2-gu-{uuid.uuid4().hex[:8]}@example.com"
    password = "StrongPassword2026!"

    # 1. Localized OTP email (Gujarati!)
    reg = client.post(
        "/api/auth/register",
        json={
            "name": "Kiran Patel",
            "email": email,
            "mobile_number": f"+9198{uuid.uuid4().int % 10**8:08d}",
            "password": password,
            "preferred_language": "gu",
        },
    )
    assert reg.status_code == 202, reg.text
    otp_emails = [m for m in transport.sent if m["to"] == email]
    assert len(otp_emails) == 1
    assert "મત્સ્ય" in otp_emails[0]["subject"]
    otp_match = re.search(r"\b(\d{6})\b", otp_emails[0]["body"])
    assert otp_match is not None
    otp_code = otp_match.group(1)

    # 2. Verify email -> Welcome email in Gujarati
    ua_chrome_mac = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/128.0.0.0 Safari/537.36"
    ver = client.post(
        "/api/auth/verify-email",
        json={"email": email, "code": otp_code},
        headers={"User-Agent": ua_chrome_mac, "cf-ipcity": "Veraval", "cf-ipcountry": "IN"},
    )
    assert ver.status_code == 200, ver.text
    token = ver.json()["access_token"]
    welcome_emails = [m for m in transport.sent if m["to"] == email and "સ્વાગત" in m["subject"]]
    assert len(welcome_emails) == 1

    # 3a. Re-login from SAME browser + OS + city -> NO new sign-in alert
    before_same = len(transport.sent)
    same_login = client.post(
        "/api/auth/login",
        json={"email_or_phone": email, "password": password},
        headers={"User-Agent": ua_chrome_mac, "cf-ipcity": "Veraval", "cf-ipcountry": "IN"},
    )
    assert same_login.status_code == 200
    assert len(transport.sent) == before_same

    # 3b. Login from NEW browser / city -> New sign-in alert with IST, place, browser, OS, reset link!
    ua_firefox_android = "Mozilla/5.0 (Android 14; Mobile; rv:128.0) Gecko/128.0 Firefox/128.0"
    new_login = client.post(
        "/api/auth/login",
        json={"email_or_phone": email, "password": password},
        headers={"User-Agent": ua_firefox_android, "cf-ipcity": "Mumbai", "cf-ipcountry": "IN"},
    )
    assert new_login.status_code == 200
    token = new_login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    signin_alerts = [m for m in transport.sent if m["to"] == email and "લોગિન" in m["subject"]]
    assert len(signin_alerts) == 1
    assert "IST" in signin_alerts[0]["body"]
    assert "Mumbai, IN" in signin_alerts[0]["body"]
    assert "Firefox" in signin_alerts[0]["body"]
    assert "Android" in signin_alerts[0]["body"]
    assert "/login?reset=1" in signin_alerts[0]["body"]

    # 4. Location shared receipt (coordinates, accuracy, IST time)
    live_res = client.post(
        "/api/location/live/start",
        headers=headers,
        json={
            "lat": 20.901234,
            "lon": 70.371234,
            "accuracy_m": 12.0,
            "duration_minutes": 30,
            "consent_confirmed": True,
        },
    )
    assert live_res.status_code == 201, live_res.text
    loc_emails = [m for m in transport.sent if m["to"] == email and "20.901234, 70.371234" in m["body"] and "±12 m" in m["body"]]
    assert len(loc_emails) == 1
    assert "IST" in loc_emails[0]["body"]

    # 5. SOS recorded receipt (coordinates, IST time, reminder to call 112 / 1554)
    sos_res = client.post(
        "/api/emergency/sos",
        headers=headers,
        json={
            "lat": 20.912345,
            "lon": 70.381234,
            "accuracy_m": 8.0,
            "vessel_name": "FV Sagar",
            "crew_count": 4,
            "emergency_nature": "Engine Failure / Adrift at Sea",
            "location_source": "gps",
        },
    )
    assert sos_res.status_code == 201, sos_res.text
    sos_id = sos_res.json()["sos_id"]
    sos_emails = [m for m in transport.sent if m["to"] == email and sos_id in m["subject"]]
    assert len(sos_emails) == 1
    assert "20.912345, 70.381234" in sos_emails[0]["body"]
    assert "112" in sos_emails[0]["body"]
    assert "1554" in sos_emails[0]["body"]
    assert "IST" in sos_emails[0]["body"]

    # 6. Feedback received confirmation email to user
    fb_res = client.post(
        "/api/feedback",
        headers=headers,
        json={"rating": 5, "message": "Great wave guidance!", "language": "gu"},
    )
    assert fb_res.status_code == 201
    fb_user_emails = [m for m in transport.sent if m["to"] == email and "પ્રતિસાદ" in m["subject"]]
    assert len(fb_user_emails) == 1

    # 7. Data export confirmation email
    exp_res = client.post("/api/user/export", headers=headers)
    assert exp_res.status_code == 200
    exp_emails = [m for m in transport.sent if m["to"] == email and "એક્સપોર્ટ" in m["subject"]]
    assert len(exp_emails) == 1

    # 8. Password reset & password-changed confirmation email
    fp = client.post("/api/auth/forgot-password", json={"email_or_phone": email})
    assert fp.status_code == 200
    reset_email = transport.sent[-1]
    reset_token = [line.strip() for line in reset_email["body"].splitlines() if line.strip()][-1]
    rp = client.post("/api/auth/reset-password", json={"token": reset_token, "new_password": "EvenStronger2026!"})
    assert rp.status_code == 200
    pwd_changed = [m for m in transport.sent if m["to"] == email and "પાસવર્ડ બદલાઈ" in m["subject"]]
    assert len(pwd_changed) == 1

    # Re-login with new password and test Account Deletion confirmation email
    relogin = client.post(
        "/api/auth/login",
        json={"email_or_phone": email, "password": "EvenStronger2026!"},
        headers={"User-Agent": ua_firefox_android, "cf-ipcity": "Mumbai", "cf-ipcountry": "IN"},
    )
    assert relogin.status_code == 200
    del_headers = {"Authorization": f"Bearer {relogin.json()['access_token']}"}
    del_res = client.delete("/api/user/account", headers=del_headers)
    assert del_res.status_code == 200
    del_emails = [m for m in transport.sent if m["to"] == email and "ખાતું કાઢી" in m["subject"]]
    assert len(del_emails) == 1
