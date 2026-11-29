"""Unit and Integration tests for ORCA Authentication & User Profile Management."""
import unittest
import os
from fastapi.testclient import TestClient

from app.main import app
from app.models.user_models import UserRole
from app.services.auth import (
    auth_service,
    create_token,
    decode_token,
    hash_password,
    verify_password,
)


class TestAuthService(unittest.TestCase):
    """Tests for AuthService password hashing, JWT generation, and role checks."""

    def test_password_hashing_and_verification(self):
        pwd = "secure_fisherman_pass_2026"
        hashed, salt = hash_password(pwd)
        self.assertTrue(verify_password(pwd, hashed, salt))
        self.assertFalse(verify_password("wrong_pass", hashed, salt))

    def test_jwt_token_encode_decode(self):
        user_id = "user_12345"
        role = "USER"
        token = create_token(user_id, role, "fisherman@matsya.app")
        payload = decode_token(token)
        self.assertIsNotNone(payload)
        self.assertEqual(payload["sub"], user_id)
        self.assertEqual(payload["role"], role)
        self.assertEqual(len(token.split(".")), 3)
        self.assertNotIn("fisherman@matsya.app", token)

    def test_invalid_jwt_token_rejection(self):
        self.assertIsNone(decode_token("invalid.tampered.token"))


class TestAuthEndpoints(unittest.TestCase):
    """Integration tests for /api/auth and /api/user endpoints."""

    def setUp(self):
        self.client = TestClient(app)

    def test_login_demo_fisherman(self):
        payload = {
            "email_or_phone": "fisherman@matsya.app",
            "password": os.environ["SEED_DEMO_FISHERMAN_PASSWORD"],
        }
        res = self.client.post("/api/auth/login", json=payload)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn("access_token", data)
        self.assertEqual(data["user"]["name"], "Captain Ramesh Koli")
        self.assertEqual(data["user"]["role"], "USER")

    def test_login_demo_government_officer(self):
        from app.core.brand import DEMO_OFFICER_EMAIL
        payload = {
            "email_or_phone": DEMO_OFFICER_EMAIL,
            "password": os.environ["SEED_DEMO_OFFICER_PASSWORD"],
        }
        res = self.client.post("/api/auth/login", json=payload)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["user"]["role"], "GOVERNMENT")

    def test_registration_and_profile_flow(self):
        import re
        from unittest.mock import patch

        sent = []

        class _CaptureEmail:
            def send(self, to_address, subject, body, html_body=None, reply_to=None):
                sent.append((to_address, subject, body))

        payload = {
            "name": "Arun Patil",
            "email": "arun.patil.coastal@orca.marine",
            "mobile_number": "9811223344",
            "password": "mypassword123",
            "preferred_language": "mr",
            "role": "USER",
        }
        with (
            patch("app.services.email.is_email_configured", return_value=True),
            patch("app.services.email.get_email_transport", return_value=_CaptureEmail()),
        ):
            res = self.client.post("/api/auth/register", json=payload)
        self.assertEqual(res.status_code, 202)
        reg_data = res.json()
        self.assertTrue(reg_data["verification_required"])
        self.assertNotIn("access_token", reg_data)
        self.assertEqual(reg_data["user"]["preferred_language"], "mr")
        self.assertFalse(reg_data["user"]["email_verified"])
        self.assertEqual(len(sent), 1)

        otp_code = re.search(r"\b(\d{6})\b", sent[0][2]).group(1)
        verify_res = self.client.post(
            "/api/auth/verify-email",
            json={"email": payload["email"], "code": otp_code},
        )
        self.assertEqual(verify_res.status_code, 200)
        verify_data = verify_res.json()
        token = verify_data["access_token"]
        self.assertTrue(verify_data["user"]["email_verified"])

        # Fetch profile using Bearer token
        headers = {"Authorization": f"Bearer {token}"}
        prof_res = self.client.get("/api/user/profile", headers=headers)
        self.assertEqual(prof_res.status_code, 200)
        prof_data = prof_res.json()
        self.assertEqual(prof_data["name"], "Arun Patil")

        # Update profile preferred language to Gujarati
        patch_res = self.client.patch("/api/user/profile", json={"preferred_language": "gu"}, headers=headers)
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.json()["preferred_language"], "gu")

    def test_duplicate_registration_rejection(self):
        payload = {
            "name": "Duplicate User",
            "email": "fisherman@matsya.app",  # already exists
            "mobile_number": "+919822334455",
            "password": "test-duplicate-user-pass",
        }
        res = self.client.post("/api/auth/register", json=payload)
        self.assertEqual(res.status_code, 400)

    def test_profile_requires_authentication(self):
        self.assertEqual(self.client.get("/api/user/profile").status_code, 401)

    def test_public_registration_cannot_self_assign_admin(self):
        payload = {
            "name": "Role Escalation Test",
            "email": "role-escalation-test@orca.example",
            "mobile_number": "+919833445566",
            "password": "safe-password-123",
            "role": "SUPER_ADMIN",
        }
        res = self.client.post("/api/auth/register", json=payload)
        self.assertEqual(res.status_code, 202)
        self.assertEqual(res.json()["user"]["role"], "USER")
        self.assertNotIn("access_token", res.json())

    def test_google_without_configuration_is_disabled(self):
        from unittest.mock import patch
        with patch.dict(os.environ, {"GOOGLE_CLIENT_ID": ""}):
            res = self.client.post("/api/auth/google", json={"google_token": "x" * 30})
        self.assertEqual(res.status_code, 503)

    def test_production_environment_never_seeds_predictable_accounts(self):
        from app.services.auth.auth_service import AuthService
        previous = os.environ.get("APP_ENV")
        os.environ["APP_ENV"] = "production"
        try:
            isolated = AuthService()
            self.assertEqual(isolated._users, {})
            self.assertEqual(isolated._lookup, {})
        finally:
            if previous is None:
                os.environ.pop("APP_ENV", None)
            else:
                os.environ["APP_ENV"] = previous

    def test_non_production_environment_seeds_demo_accounts(self):
        from app.core.brand import DEMO_OFFICER_EMAIL
        from app.services.auth.auth_service import AuthService
        previous = os.environ.get("APP_ENV")
        os.environ["APP_ENV"] = "development"
        try:
            isolated = AuthService()
            self.assertIn("fisherman@matsya.app", isolated._lookup)
            self.assertIn(DEMO_OFFICER_EMAIL, isolated._lookup)
        finally:
            if previous is None:
                os.environ.pop("APP_ENV", None)
            else:
                os.environ["APP_ENV"] = previous


if __name__ == "__main__":
    unittest.main()
