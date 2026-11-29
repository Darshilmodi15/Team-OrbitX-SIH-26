"""Comprehensive tests for B1: 6-digit email OTP verification, hashing, expiry, attempts, cooldown, rate limits, and Alembic 0008."""
from datetime import datetime, timedelta, timezone
import re
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.db.models import EmailVerificationOTP, User
from app.db.session import get_db_context
from app.main import app
from app.services.auth.auth_service import create_token, hash_password
from app.services.email import EmailDelivery, render_verification_otp_email
from app.services.rate_limit import rate_limiter


def _extract_otp(text_body: str) -> str:
    m = re.search(r"\b(\d{6})\b", text_body)
    assert m, f"Expected 6-digit OTP in email body: {text_body!r}"
    return m.group(1)


def test_render_verification_otp_email_branding_and_no_remote_images():
    subject, text_body, html_body = render_verification_otp_email("482913", expiry_minutes=10)
    assert "Matsya" in subject
    assert "482913" in text_body
    assert "10 minutes" in text_body
    assert "482913" in html_body
    assert "10 minutes" in html_body
    assert "#2FB5A3" in html_body
    assert "<img" not in html_body.lower()
    assert "http://" not in html_body.lower()
    assert "https://" not in html_body.lower()


def test_fake_address_cannot_access_account_without_otp_and_otp_stored_hashed():
    client = TestClient(app)
    sent = []

    class CaptureTransport:
        def send(self, to_address, subject, body, html_body=None, reply_to=None):
            sent.append((to_address, subject, body, html_body))
            return EmailDelivery("sent", provider="resend", status_code=200)

    fake_email = "xyz@gmail.com"
    with (
        patch("app.services.email.is_email_configured", return_value=True),
        patch("app.services.email.get_email_transport", return_value=CaptureTransport()),
    ):
        reg = client.post(
            "/api/auth/register",
            json={
                "name": "Fake Signup",
                "email": fake_email,
                "mobile_number": "+919866778899",
                "password": "FakePassword123!",
            },
        )

    assert reg.status_code == 202, reg.text
    body = reg.json()
    assert body["verification_required"] is True
    assert "access_token" not in body
    assert body["user"]["email_verified"] is False
    assert len(sent) == 1
    assert sent[0][0] == fake_email
    assert sent[0][3] and "#2FB5A3" in sent[0][3]

    otp_code = _extract_otp(sent[0][2])
    # Code must never appear in API response or plaintext DB column
    assert otp_code not in reg.text
    with get_db_context() as db:
        otp_row = db.query(EmailVerificationOTP).filter(EmailVerificationOTP.email == fake_email).first()
        assert otp_row is not None
        assert otp_row.code_hash != otp_code
        assert len(otp_row.code_hash) == 64
        assert otp_row.attempts == 0
        assert otp_row.max_attempts == 5

    # Unverified account cannot log in and receives structured 403
    login_res = client.post(
        "/api/auth/login",
        json={"email_or_phone": fake_email, "password": "FakePassword123!"},
    )
    assert login_res.status_code == 403
    detail = login_res.json()["detail"]
    assert detail["code"] == "EMAIL_VERIFICATION_REQUIRED"
    assert detail["email"] == fake_email
    assert detail["resend_cooldown_seconds"] > 0
    assert "access_token" not in login_res.text

    # Even a pre-existing JWT for an unverified email account is blocked at get_current_user_from_header
    forged_session = create_token(body["user"]["id"], "USER", fake_email)
    prof_blocked = client.get("/api/user/profile", headers={"Authorization": f"Bearer {forged_session}"})
    assert prof_blocked.status_code == 403
    assert prof_blocked.json()["detail"]["code"] == "EMAIL_VERIFICATION_REQUIRED"

    # Once verified with the 6-digit OTP, account becomes active and receives JWT
    verify = client.post("/api/auth/verify-email", json={"email": fake_email, "code": otp_code})
    assert verify.status_code == 200, verify.text
    v_body = verify.json()
    assert v_body["access_token"]
    assert v_body["user"]["email_verified"] is True

    prof_ok = client.get("/api/user/profile", headers={"Authorization": f"Bearer {v_body['access_token']}"})
    assert prof_ok.status_code == 200
    assert prof_ok.json()["email_verified"] is True


def test_existing_unverified_account_verifies_at_next_login():
    client = TestClient(app)
    legacy_email = f"legacy-{uuid.uuid4().hex[:8]}@example.com"
    pwd_hash, salt = hash_password("LegacyPass2026!")

    with get_db_context() as db:
        db.add(
            User(
                id=str(uuid.uuid4()),
                name="Legacy Fisher",
                email=legacy_email,
                password_hash=pwd_hash,
                password_salt=salt,
                preferred_language="en",
                role="USER",
                is_active=True,
                email_verified=False,
                phone_verified=False,
            )
        )

    sent = []

    class CaptureTransport:
        def send(self, to_address, subject, body, html_body=None, reply_to=None):
            sent.append((to_address, subject, body))
            return EmailDelivery("sent", provider="resend", status_code=200)

    # Wrong password still returns 401 and does not send OTP
    with (
        patch("app.services.email.is_email_configured", return_value=True),
        patch("app.services.email.get_email_transport", return_value=CaptureTransport()),
    ):
        wrong = client.post("/api/auth/login", json={"email_or_phone": legacy_email, "password": "WrongPassword"})
        assert wrong.status_code == 401
        assert len(sent) == 0

        # Correct password triggers OTP dispatch in background and returns 403 EMAIL_VERIFICATION_REQUIRED
        need_verify = client.post("/api/auth/login", json={"email_or_phone": legacy_email, "password": "LegacyPass2026!"})
        assert need_verify.status_code == 403
        assert need_verify.json()["detail"]["code"] == "EMAIL_VERIFICATION_REQUIRED"
        assert len(sent) == 1

    otp_code = _extract_otp(sent[0][2])
    verify = client.post("/api/auth/verify-email", json={"email": legacy_email, "code": otp_code})
    assert verify.status_code == 200
    assert verify.json()["user"]["email_verified"] is True

    # Subsequent login now succeeds with 200
    login_ok = client.post("/api/auth/login", json={"email_or_phone": legacy_email, "password": "LegacyPass2026!"})
    assert login_ok.status_code == 200
    assert login_ok.json()["access_token"]


def test_otp_expiry_10_minutes_and_max_5_attempts_and_60s_cooldown():
    client = TestClient(app)
    sent = []

    class CaptureTransport:
        def send(self, to_address, subject, body, html_body=None, reply_to=None):
            sent.append((to_address, subject, body))
            return EmailDelivery("sent", provider="resend", status_code=200)

    email = f"otp-rules-{uuid.uuid4().hex[:8]}@example.com"
    with (
        patch("app.services.email.is_email_configured", return_value=True),
        patch("app.services.email.get_email_transport", return_value=CaptureTransport()),
    ):
        reg = client.post(
            "/api/auth/register",
            json={
                "name": "Rules Fisher",
                "email": email,
                "mobile_number": "+919877889900",
                "password": "Password123!",
            },
        )
        assert reg.status_code == 202
        first_otp = _extract_otp(sent[0][2])

        # Immediate resend hits 60-second cooldown
        resend_early = client.post("/api/auth/resend-verification", json={"email": email})
        assert resend_early.status_code == 429
        assert resend_early.json()["detail"]["code"] == "OTP_COOLDOWN"
        assert int(resend_early.headers["Retry-After"]) >= 1
        assert len(sent) == 1

        # 4 wrong attempts decrement remaining count; 5th locks the OTP permanently
        wrong_code = "000000" if first_otp != "000000" else "999999"
        for attempt in range(1, 5):
            bad = client.post("/api/auth/verify-email", json={"email": email, "code": wrong_code})
            assert bad.status_code == 400
            assert f"{5 - attempt} attempt(s) remaining" in bad.json()["detail"]

        fifth = client.post("/api/auth/verify-email", json={"email": email, "code": wrong_code})
        assert fifth.status_code == 429
        assert fifth.json()["detail"]["code"] == "OTP_MAX_ATTEMPTS"

        # Even the previously valid code is now rejected because 5 attempts consumed the OTP
        after_lock = client.post("/api/auth/verify-email", json={"email": email, "code": first_otp})
        assert after_lock.status_code == 400

        # Age created_at past 60s -> resend now succeeds and issues a fresh OTP
        with get_db_context() as db:
            row = db.query(EmailVerificationOTP).filter(EmailVerificationOTP.email == email).first()
            row.created_at = datetime.now(timezone.utc) - timedelta(seconds=65)

        resend_ok = client.post("/api/auth/resend-verification", json={"email": email})
        assert resend_ok.status_code == 200
        assert len(sent) == 2
        second_otp = _extract_otp(sent[1][2])

        # Force 10-minute expiry on the second OTP -> rejected cleanly
        with get_db_context() as db:
            latest = (
                db.query(EmailVerificationOTP)
                .filter(EmailVerificationOTP.email == email, EmailVerificationOTP.consumed_at.is_(None))
                .first()
            )
            latest.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            latest.created_at = datetime.now(timezone.utc) - timedelta(minutes=11)

        expired = client.post("/api/auth/verify-email", json={"email": email, "code": second_otp})
        assert expired.status_code == 400
        assert "expired" in expired.json()["detail"].lower()

        # Resend a 3rd OTP and verify cleanly
        resend_third = client.post("/api/auth/resend-verification", json={"email": email})
        assert resend_third.status_code == 200
        third_otp = _extract_otp(sent[2][2])
        ok = client.post("/api/auth/verify-email", json={"email": email, "code": third_otp})
        assert ok.status_code == 200


def test_otp_rate_limits_per_ip_and_per_email():
    rate_limiter.clear()
    client = TestClient(app)
    target = f"ratelimit-{uuid.uuid4().hex[:8]}@example.com"

    # Per-email rate limit on resend-verification (5 / 15min) across distinct IPs
    for i in range(5):
        r = client.post(
            "/api/auth/resend-verification",
            json={"email": target},
            headers={"X-Forwarded-For": f"198.51.100.{i + 1}"},
        )
        assert r.status_code == 200
    r_blocked_email = client.post(
        "/api/auth/resend-verification",
        json={"email": target},
        headers={"X-Forwarded-For": "198.51.100.99"},
    )
    assert r_blocked_email.status_code == 429

    # Per-IP rate limit on resend-verification (10 / 15min) across distinct emails
    for i in range(10):
        r = client.post(
            "/api/auth/resend-verification",
            json={"email": f"unique-ip-{i}@example.com"},
            headers={"X-Forwarded-For": "203.0.113.55"},
        )
        assert r.status_code == 200
    r_blocked_ip = client.post(
        "/api/auth/resend-verification",
        json={"email": "unique-ip-11@example.com"},
        headers={"X-Forwarded-For": "203.0.113.55"},
    )
    assert r_blocked_ip.status_code == 429

    # Per-email rate limit on verify-email (10 / 5min) across distinct IPs
    for i in range(10):
        r = client.post(
            "/api/auth/verify-email",
            json={"email": "verify-limit@example.com", "code": "123456"},
            headers={"X-Forwarded-For": f"192.0.2.{i + 1}"},
        )
        assert r.status_code == 400
    r_verify_blocked = client.post(
        "/api/auth/verify-email",
        json={"email": "verify-limit@example.com", "code": "123456"},
        headers={"X-Forwarded-For": "192.0.2.99"},
    )
    assert r_verify_blocked.status_code == 429
    rate_limiter.clear()


def test_production_rejects_registration_when_email_delivery_unconfigured(monkeypatch):
    client = TestClient(app)
    monkeypatch.setenv("APP_ENV", "production")
    with patch("app.services.email.is_email_configured", return_value=False):
        res = client.post(
            "/api/auth/register",
            json={
                "name": "Prod Fisher",
                "email": "prod-check@example.com",
                "mobile_number": "+919888990011",
                "password": "StrongPassword123!",
            },
        )
    assert res.status_code == 503
    assert res.json()["detail"] == "EMAIL_VERIFICATION_DELIVERY_UNCONFIGURED"


def test_alembic_0008_migration_upgrade_and_downgrade(tmp_path, monkeypatch):
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect

    db_file = tmp_path / "alembic_b1.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    backend_root = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_root / "alembic"))

    command.upgrade(cfg, "head")
    eng = create_engine(db_url)
    try:
        insp = inspect(eng)
        assert "email_verification_otps" in insp.get_table_names()
        user_cols = {c["name"] for c in insp.get_columns("users")}
        assert {"email_verified", "email_verified_at", "phone_verified"}.issubset(user_cols)
    finally:
        eng.dispose()

    command.downgrade(cfg, "0007_sih_upgrades")
    eng2 = create_engine(db_url)
    try:
        insp2 = inspect(eng2)
        assert "email_verification_otps" not in insp2.get_table_names()
        user_cols2 = {c["name"] for c in insp2.get_columns("users")}
        assert "email_verified" not in user_cols2
        assert "phone_verified" not in user_cols2
    finally:
        eng2.dispose()
