"""I3 tests: failed-login audit logging (no passwords), Admin Portal visibility, and spike alerting."""
import os
from unittest.mock import patch
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from app.db.models import EmailOutbox, FailedLoginEvent
from app.db.session import get_db_context
from app.main import app
from app.models.user_models import UserRole
from app.services.email import EmailDelivery
from app.services.notifications.outbox import process_outbox_batch
from tests.auth_helpers import register_and_verify


def test_alembic_0013_failed_login_logs_upgrade_and_downgrade(tmp_path, monkeypatch):
    db_file = tmp_path / "alembic_i3.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    cfg = Config(os.path.join(os.path.dirname(os.path.dirname(__file__)), "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file}")

    command.upgrade(cfg, "head")
    eng = create_engine(f"sqlite:///{db_file}")
    assert inspect(eng).has_table("failed_login_events")

    command.downgrade(cfg, "0012_notifications_outbox")
    assert not inspect(eng).has_table("failed_login_events")

    command.upgrade(cfg, "head")
    assert inspect(eng).has_table("failed_login_events")
    eng.dispose()


def test_failed_logins_are_logged_without_passwords_and_shown_in_admin_portal(monkeypatch):
    client = TestClient(app)
    _fisher, fisher_token = register_and_verify(
        client,
        email="fisher-i3@example.com",
        password="ValidPassword-123!",
        name="Fisher I3",
    )
    _admin, admin_token = register_and_verify(
        client,
        email="admin-i3@example.com",
        password="AdminPassword-123!",
        name="Admin I3",
        role=UserRole.SUPER_ADMIN,
    )

    secret_wrong_pw = "SuperSecretWrongPassword-NEVER-LOG-ME!"
    # 1. Invalid password login
    r1 = client.post(
        "/api/auth/login",
        json={"email_or_phone": "fisher-i3@example.com", "password": secret_wrong_pw},
    )
    assert r1.status_code == 401

    # 2. Regular user blocked from officer/admin portal login
    r2 = client.post(
        "/api/auth/portal-login",
        json={"email_or_phone": "fisher-i3@example.com", "password": "ValidPassword-123!"},
    )
    assert r2.status_code == 403

    # 3. Invalid Google login when unconfigured
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "")
    r3 = client.post(
        "/api/auth/google",
        json={"google_token": "fake.google.token.payload.signature.0123456789abcdef"},
    )
    assert r3.status_code == 503

    # Verify DB rows exist, contain reason codes, and NEVER contain passwords
    with get_db_context() as db:
        rows = db.query(FailedLoginEvent).order_by(FailedLoginEvent.created_at.desc()).all()
        assert len(rows) >= 3
        reasons = {row.reason_code for row in rows}
        assert "INVALID_CREDENTIALS" in reasons
        assert "PORTAL_ROLE_FORBIDDEN" in reasons
        assert "GOOGLE_UNCONFIGURED" in reasons
        for row in rows:
            blob = f"{row.endpoint}|{row.reason_code}|{row.identifier_masked}|{row.ip_address}|{row.user_agent}"
            assert secret_wrong_pw not in blob
            assert "ValidPassword-123!" not in blob
            assert "fake.google.token" not in blob

    # Non-admin cannot view /api/admin/failed-logins
    assert (
        client.get(
            "/api/admin/failed-logins",
            headers={"Authorization": f"Bearer {fisher_token}"},
        ).status_code
        == 403
    )

    # Admin overview & dedicated endpoint return counts and recent failures
    overview = client.get(
        "/api/admin/overview",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert overview.status_code == 200, overview.text
    ov_data = overview.json()
    assert ov_data["failed_logins_24h"] >= 3
    assert ov_data["failed_logins_1h"] >= 3
    assert len(ov_data["recent_failed_logins"]) >= 3

    detail = client.get(
        "/api/admin/failed-logins?hours=24&limit=10",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert detail.status_code == 200, detail.text
    det_data = detail.json()
    assert det_data["failed_logins_24h"] >= 3
    assert "INVALID_CREDENTIALS" in det_data["reason_counts_24h"]


def test_failed_login_spike_triggers_single_admin_alert_email(monkeypatch):
    client = TestClient(app)
    monkeypatch.setenv("ADMIN_NOTIFY_EMAIL", "admin-spike@matsya.app")
    monkeypatch.setenv("FAILED_LOGIN_SPIKE_THRESHOLD", "3")
    monkeypatch.setenv("FAILED_LOGIN_SPIKE_WINDOW_MINUTES", "15")
    monkeypatch.setenv("FAILED_LOGIN_SPIKE_COOLDOWN_MINUTES", "30")

    sent: list[tuple[str, str, str]] = []

    class _Capture:
        def send(self, to_address, subject, body, html_body=None, reply_to=None, from_address=None):
            sent.append((to_address, subject, body))
            return EmailDelivery("sent", provider="test")

    with (
        patch("app.services.email.is_email_configured", return_value=True),
        patch("app.services.email.get_email_transport", return_value=_Capture()),
    ):
        for i in range(4):
            res = client.post(
                "/api/auth/login",
                json={"email_or_phone": f"target{i}@example.com", "password": f"WrongPass-{i}-SECRET"},
            )
            assert res.status_code == 401

        with get_db_context() as db:
            process_outbox_batch(db, limit=10)
            outbox_rows = db.query(EmailOutbox).filter(EmailOutbox.to_address == "admin-spike@matsya.app").all()
            assert len(outbox_rows) == 1

    spike_alerts = [s for s in sent if "Failed login spike" in s[1]]
    assert len(spike_alerts) == 1
    assert "INVALID_CREDENTIALS" in spike_alerts[0][2]
    assert "WrongPass-" not in spike_alerts[0][2]
