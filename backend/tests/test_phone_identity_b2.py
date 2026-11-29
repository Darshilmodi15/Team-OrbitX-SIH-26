"""Tests for B2: required phone number validation, E.164 normalization, phone_verified=false, and SMS OTP seam."""
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.services.auth.phone import normalize_phone_number, phone_lookup_variants
from app.services.auth.phone_verification import PhoneVerificationService
from app.services.sms import SMSDelivery
from tests.auth_helpers import register_and_verify


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("9876543210", "+919876543210"),
        ("09876543210", "+919876543210"),
        ("919876543210", "+919876543210"),
        ("+91 98765 43210", "+919876543210"),
        ("+91-98765-43210", "+919876543210"),
        ("0091 9876543210", "+919876543210"),
        ("+44 7911 123456", "+447911123456"),
        ("+1 (415) 555-2671", "+14155552671"),
    ],
)
def test_normalize_phone_number_valid_indian_and_international(raw, expected):
    assert normalize_phone_number(raw) == expected


@pytest.mark.parametrize(
    "invalid",
    [
        "",
        "   ",
        "12345",
        "1234567890",      # Indian mobile numbers start with 6-9
        "+911234567890",   # Indian +91 starting with 1 is invalid
        "+91987654321",    # only 9 digits after +91
        "+9198765432101",  # 11 digits after +91
        "+0123456789",     # E.164 country code cannot start with 0
        "not-a-phone",
    ],
)
def test_normalize_phone_number_rejects_invalid(invalid):
    with pytest.raises(ValueError):
        normalize_phone_number(invalid)


def test_signup_requires_phone_normalizes_and_marks_phone_unverified():
    client = TestClient(app)

    # Missing mobile_number rejected with 422
    missing = client.post(
        "/api/auth/register",
        json={"name": "No Phone Fisher", "email": "nophone@example.com", "password": "Password123!"},
    )
    assert missing.status_code == 422

    # Invalid mobile_number rejected with 422
    invalid = client.post(
        "/api/auth/register",
        json={
            "name": "Bad Phone Fisher",
            "email": "badphone@example.com",
            "mobile_number": "12345",
            "password": "Password123!",
        },
    )
    assert invalid.status_code == 422

    # Valid formatted Indian mobile normalizes to +91XXXXXXXXXX with phone_verified=False
    email = f"b2-in-{uuid.uuid4().hex[:8]}@example.com"
    body, token = register_and_verify(
        client,
        name="Captain Gujarat",
        email=email,
        mobile_number="+91 98250 11223",
        password="StrongPassword123!",
    )
    assert body["user"]["mobile_number"] == "+919825011223"
    assert body["user"]["phone_verified"] is False
    assert body["user"]["email_verified"] is True

    # Profile endpoint also returns normalized phone and phone_verified=False
    prof = client.get("/api/user/profile", headers={"Authorization": f"Bearer {token}"})
    assert prof.status_code == 200
    assert prof.json()["mobile_number"] == "+919825011223"
    assert prof.json()["phone_verified"] is False

    # Duplicate mobile in alternate raw format is rejected
    dup = client.post(
        "/api/auth/register",
        json={
            "name": "Another Captain",
            "email": f"b2-dup-{uuid.uuid4().hex[:8]}@example.com",
            "mobile_number": "9825011223",
            "password": "StrongPassword123!",
        },
    )
    assert dup.status_code == 400

    # User can sign in using bare 10 digits or formatted +91
    for variant in ("9825011223", "+91 98250 11223", "+919825011223"):
        login_res = client.post(
            "/api/auth/login",
            json={"email_or_phone": variant, "password": "StrongPassword123!"},
        )
        assert login_res.status_code == 200
        assert login_res.json()["user"]["phone_verified"] is False


def test_signup_accepts_international_e164_phone():
    client = TestClient(app)
    email = f"b2-intl-{uuid.uuid4().hex[:8]}@example.com"
    body, _ = register_and_verify(
        client,
        name="International Crew",
        email=email,
        mobile_number="+44 7911 123456",
        password="StrongPassword123!",
    )
    assert body["user"]["mobile_number"] == "+447911123456"
    assert body["user"]["phone_verified"] is False


def test_phone_verification_service_seam_disabled_by_default_and_extensible(monkeypatch):
    monkeypatch.delenv("ENABLE_PHONE_OTP", raising=False)
    svc = PhoneVerificationService()
    assert svc.is_enabled() is False
    res = svc.send_verification_code("+919876543210", "123456")
    assert res.status == "not_configured"
    assert res.channel == "none"
    assert "+919876543210" in phone_lookup_variants("9876543210")
    assert "9876543210" in phone_lookup_variants("+91 98765 43210")

    # When future DLT SMS transport + ENABLE_PHONE_OTP=true are configured, SMS channel activates cleanly
    monkeypatch.setenv("ENABLE_PHONE_OTP", "true")

    class _FakeSMS:
        def send(self, dest, msg):
            return SMSDelivery("sent", provider_reference="MSG-001", reason="msg91")

    with (
        patch("app.services.auth.phone_verification.is_sms_configured", return_value=True),
        patch("app.services.auth.phone_verification.get_sms_transport", return_value=_FakeSMS()),
    ):
        assert svc.is_enabled() is True
        delivered = svc.send_verification_code("+919876543210", "654321")
        assert delivered.status == "sent"
        assert delivered.channel == "sms"
        assert delivered.provider_reference == "MSG-001"
