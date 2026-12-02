import itertools
import re
import uuid
from unittest.mock import patch

from app.db.models import User
from app.db.session import get_db_context
from app.models.user_models import UserRole
from app.services.auth.auth_service import auth_service, create_token

_PHONE_COUNTER = itertools.count(7000000001)


def next_test_phone() -> str:
    return f"+91{next(_PHONE_COUNTER)}"


def register_and_verify(
    client,
    *,
    name: str = "Test User",
    email: str | None = None,
    mobile_number: str | None = None,
    password: str = "safe-password-123",
    preferred_language: str = "en",
    role: UserRole = UserRole.USER,
):
    """Registers an account and completes the real 6-digit email OTP verification flow."""
    from app.db.base import Base
    from app.db.session import engine

    Base.metadata.create_all(bind=engine)
    target_email = email or f"test-{uuid.uuid4()}@example.com"
    target_phone = mobile_number or next_test_phone()
    captured: list[tuple[str, str, str]] = []

    class _CaptureEmail:
        def send(self, to_address, subject, body, html_body=None, reply_to=None):
            captured.append((to_address, subject, body))

    payload = {
        "name": name,
        "email": target_email,
        "mobile_number": target_phone,
        "password": password,
        "preferred_language": preferred_language,
    }

    with (
        patch("app.services.email.is_email_configured", return_value=True),
        patch("app.services.email.get_email_transport", return_value=_CaptureEmail()),
    ):
        reg_resp = client.post("/api/auth/register", json=payload)

    assert reg_resp.status_code == 202, reg_resp.text
    assert captured, "Expected verification OTP email to be dispatched"
    user_emails = [body for to_addr, _subj, body in captured if to_addr.lower() == target_email.lower()]
    assert user_emails, f"Expected verification OTP email to {target_email}, got {[c[0] for c in captured]}"
    match = re.search(r"\b(\d{6})\b", user_emails[-1])
    assert match, f"6-digit OTP not found in email body: {user_emails[-1]!r}"
    otp_code = match.group(1)

    verify_resp = client.post(
        "/api/auth/verify-email",
        json={"email": target_email, "code": otp_code},
    )
    assert verify_resp.status_code == 200, verify_resp.text
    body = verify_resp.json()
    user_id = body["user"]["id"]
    token = body["access_token"]

    if role != UserRole.USER:
        if user_id in auth_service._users:
            auth_service._users[user_id]["role"] = role
        with get_db_context() as db:
            db.query(User).filter(User.id == user_id).update({"role": role.value})
        token = create_token(user_id, role.value, target_email)
        body["access_token"] = token
        body["user"]["role"] = role.value

    return body, token


def authenticate_client(client, role: UserRole = UserRole.USER):
    _, token = register_and_verify(client, role=role)
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client
