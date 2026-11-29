"""Regression tests for B3: password reset works seamlessly alongside B1 (email OTP) and B2 (split email + phone)."""
from datetime import datetime, timedelta, timezone
import re
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.db.models import PasswordResetToken
from app.db.session import get_db_context
from app.main import app
from app.services.email import EmailDelivery
from app.services.rate_limit import rate_limiter
from tests.auth_helpers import register_and_verify


def _extract_reset_code(text_body: str) -> str:
    return [line.strip() for line in text_body.splitlines() if line.strip()][-1]


def test_verified_user_password_reset_revokes_sessions_and_works_with_email_and_phone():
    rate_limiter.clear()
    client = TestClient(app)
    email = f"b3-verified-{uuid.uuid4().hex[:8]}@example.com"
    phone = "+919820112233"

    _, initial_token = register_and_verify(
        client,
        name="Captain Reset",
        email=email,
        mobile_number=phone,
        password="OldPassword!2026",
    )
    assert client.get("/api/user/profile", headers={"Authorization": f"Bearer {initial_token}"}).status_code == 200

    sent = []

    class CaptureTransport:
        def send(self, to_address, subject, body, html_body=None, reply_to=None):
            sent.append((to_address, subject, body, html_body))
            return EmailDelivery("sent", provider="resend", status_code=200)

    with (
        patch("app.services.email.is_email_configured", return_value=True),
        patch("app.services.email.get_email_transport", return_value=CaptureTransport()),
    ):
        req = client.post("/api/auth/forgot-password", json={"email_or_phone": email})
    assert req.status_code == 200
    assert len(sent) == 1
    reset_code = _extract_reset_code(sent[0][2])

    # Confirm password reset
    confirm = client.post(
        "/api/auth/reset-password",
        json={"token": reset_code, "new_password": "NewStrongPassword!2026"},
    )
    assert confirm.status_code == 200

    # Previous session token is revoked
    assert client.get("/api/user/profile", headers={"Authorization": f"Bearer {initial_token}"}).status_code == 401

    # Old password fails
    old_login = client.post("/api/auth/login", json={"email_or_phone": email, "password": "OldPassword!2026"})
    assert old_login.status_code == 401

    # New password works via email AND via bare/normalized mobile number
    email_login = client.post("/api/auth/login", json={"email_or_phone": email, "password": "NewStrongPassword!2026"})
    assert email_login.status_code == 200
    assert email_login.json()["user"]["email_verified"] is True
    assert email_login.json()["user"]["phone_verified"] is False

    phone_login = client.post("/api/auth/login", json={"email_or_phone": "9820112233", "password": "NewStrongPassword!2026"})
    assert phone_login.status_code == 200
    assert phone_login.json()["user"]["mobile_number"] == phone

    # Token replay fails
    replay = client.post("/api/auth/reset-password", json={"token": reset_code, "new_password": "AnotherPassword!2026"})
    assert replay.status_code == 400
    rate_limiter.clear()


def test_expired_password_reset_token_is_rejected():
    rate_limiter.clear()
    client = TestClient(app)
    email = f"b3-expired-{uuid.uuid4().hex[:8]}@example.com"
    register_and_verify(client, name="Expired Token User", email=email, password="InitPassword!2026")

    sent = []

    class CaptureTransport:
        def send(self, to_address, subject, body, html_body=None, reply_to=None):
            sent.append(body)
            return EmailDelivery("sent", provider="resend", status_code=200)

    with (
        patch("app.services.email.is_email_configured", return_value=True),
        patch("app.services.email.get_email_transport", return_value=CaptureTransport()),
    ):
        assert client.post("/api/auth/forgot-password", json={"email_or_phone": email}).status_code == 200

    reset_code = _extract_reset_code(sent[0])
    with get_db_context() as db:
        row = db.query(PasswordResetToken).first()
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)

    res = client.post("/api/auth/reset-password", json={"token": reset_code, "new_password": "ShouldNotWork!2026"})
    assert res.status_code == 400
    rate_limiter.clear()


def test_unverified_account_password_reset_still_requires_email_otp_before_activation():
    rate_limiter.clear()
    client = TestClient(app)
    email = f"b3-unverified-{uuid.uuid4().hex[:8]}@example.com"
    sent = []

    class CaptureTransport:
        def send(self, to_address, subject, body, html_body=None, reply_to=None):
            sent.append((subject, body))
            return EmailDelivery("sent", provider="resend", status_code=200)

    with (
        patch("app.services.email.is_email_configured", return_value=True),
        patch("app.services.email.get_email_transport", return_value=CaptureTransport()),
    ):
        reg = client.post(
            "/api/auth/register",
            json={
                "name": "Unverified Reset User",
                "email": email,
                "mobile_number": "+919820445566",
                "password": "InitialPassword!2026",
            },
        )
        assert reg.status_code == 202
        otp_code = re.search(r"\b(\d{6})\b", sent[-1][1]).group(1)

        assert client.post("/api/auth/forgot-password", json={"email_or_phone": email}).status_code == 200
        reset_code = _extract_reset_code(sent[-1][1])

        assert (
            client.post(
                "/api/auth/reset-password",
                json={"token": reset_code, "new_password": "ResetPassword!2026"},
            ).status_code
            == 200
        )

        # Logging in with the new password still requires completing email OTP verification
        login_res = client.post(
            "/api/auth/login",
            json={"email_or_phone": email, "password": "ResetPassword!2026"},
        )
        assert login_res.status_code == 403
        assert login_res.json()["detail"]["code"] == "EMAIL_VERIFICATION_REQUIRED"

        # Completing email OTP activates the account and allows subsequent login with the new password
        verify = client.post("/api/auth/verify-email", json={"email": email, "code": otp_code})
        assert verify.status_code == 200
        assert verify.json()["access_token"]

        login_ok = client.post(
            "/api/auth/login",
            json={"email_or_phone": email, "password": "ResetPassword!2026"},
        )
        assert login_ok.status_code == 200
    rate_limiter.clear()
