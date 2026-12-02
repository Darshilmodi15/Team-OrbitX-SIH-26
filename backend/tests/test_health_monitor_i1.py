"""I1 tests: deep /health check (API, DB, email) and 5-minute synthetic login monitor + failure alerting."""
from unittest.mock import patch
from fastapi.testclient import TestClient

from app.main import app
from app.models.user_models import UserRole
from app.services.email import EmailDelivery
from app.services.health_monitor import (
    build_health_report,
    is_neon_pooled_url,
    reset_health_monitor_state,
    run_synthetic_login_check_inprocess,
)
from tests.auth_helpers import register_and_verify


def test_health_endpoint_reports_api_db_and_email_checks():
    client = TestClient(app)
    res = client.get("/health")
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["status"] == "healthy"
    assert data["login_available"] is True
    assert data["checks"]["api"]["status"] == "ok"
    assert data["checks"]["database"]["status"] == "ok"
    assert isinstance(data["checks"]["database"]["latency_ms"], (int, float))
    assert "email" in data["checks"]
    assert "synthetic_login" in data

    # HEAD /health must also succeed for external uptime probes (e.g., UptimeRobot HTTP default)
    head_res = client.head("/health")
    assert head_res.status_code == 200
    assert head_res.content == b""


def test_health_returns_503_when_database_fails():
    client = TestClient(app)
    with patch("app.services.health_monitor.engine.connect", side_effect=RuntimeError("neon_down")):
        res = client.get("/health")
        head_res = client.head("/health")
    assert res.status_code == 503
    assert head_res.status_code == 503
    assert head_res.content == b""
    data = res.json()
    assert data["status"] == "unhealthy"
    assert data["login_available"] is False
    assert data["checks"]["database"]["status"] == "error"
    assert data["checks"]["database"]["error_class"] == "RuntimeError"


def test_health_strict_mode_checks_email_provider_and_returns_503_on_failure(monkeypatch):
    client = TestClient(app)
    monkeypatch.setenv("EMAIL_PROVIDER", "resend")
    monkeypatch.setenv("RESEND_API_KEY", "")
    monkeypatch.setenv("SMTP_HOST", "")
    res = client.get("/health?strict=1")
    assert res.status_code == 503
    assert res.json()["status"] == "degraded"
    assert res.json()["checks"]["email"]["configured"] is False

    # Configured Resend key + failing live probe -> 503
    reset_health_monitor_state()
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_12345")

    class _BadResp:
        status_code = 401
        text = '{"message":"Invalid API key"}'

    with patch("app.services.health_monitor.httpx.Client.get", return_value=_BadResp()):
        code, payload = build_health_report(strict_email=True, live_email=True, bypass_cache=True)
    assert code == 503
    assert payload["checks"]["email"]["status"] == "error"

    # Configured Resend key + 200 live probe -> 200 healthy
    class _OkResp:
        status_code = 200
        text = '{"data":[]}'

    with patch("app.services.health_monitor.httpx.Client.get", return_value=_OkResp()):
        code, payload = build_health_report(strict_email=True, live_email=True, bypass_cache=True)
    assert code == 200
    assert payload["status"] == "healthy"
    assert payload["checks"]["email"]["status"] == "ok"


def test_neon_pooled_url_detection():
    assert is_neon_pooled_url("postgresql://u:p@ep-cool-sea-1234-pooler.ap-southeast-1.aws.neon.tech/neondb") is True
    assert is_neon_pooled_url("postgresql://u:p@ep-cool-sea-1234.ap-southeast-1.aws.neon.tech/neondb") is False
    assert is_neon_pooled_url("sqlite:///:memory:") is None


def test_synthetic_login_check_passes_fails_alerts_and_recovers(monkeypatch):
    client = TestClient(app)
    monitor_email = "synthetic-test@matsya.app"
    monitor_password = "SynthMonitor-Strong-Password-99!"
    register_and_verify(client, email=monitor_email, password=monitor_password, name="Synthetic Monitor")

    monkeypatch.setenv("SYNTHETIC_LOGIN_EMAIL", monitor_email)
    monkeypatch.setenv("SYNTHETIC_LOGIN_PASSWORD", monitor_password)
    monkeypatch.setenv("ADMIN_NOTIFY_EMAIL", "admin-alerts@matsya.app")

    sent_emails: list[tuple[str, str, str]] = []

    class _CaptureTransport:
        def send(self, to_address, subject, body, html_body=None, reply_to=None, from_address=None):
            sent_emails.append((to_address, subject, body))
            return EmailDelivery("sent", provider="test")

    with (
        patch("app.services.email.is_email_configured", return_value=True),
        patch("app.services.email.get_email_transport", return_value=_CaptureTransport()),
        patch("app.services.health_monitor.get_email_transport", return_value=_CaptureTransport()),
    ):
        # 1. Passing check sends zero emails (no new-signin email spam!) and cleans up its session
        from app.db.models import EmailOutbox
        from app.db.session import SessionLocal

        with SessionLocal() as db:
            outbox_before = db.query(EmailOutbox).filter(EmailOutbox.to_address == monitor_email).count()

        ok_res = run_synthetic_login_check_inprocess()
        assert ok_res["ok"] is True
        assert ok_res["consecutive_failures"] == 0
        assert len(sent_emails) == 0

        with SessionLocal() as db:
            outbox_after = db.query(EmailOutbox).filter(EmailOutbox.to_address == monitor_email).count()
        assert outbox_after == outbox_before

        # 2. Failing check sends ONE alert email (clear reason, never containing the password!)
        fail_res = run_synthetic_login_check_inprocess(password="WrongPassword-ShouldFail!")
        assert fail_res["ok"] is False
        assert fail_res["consecutive_failures"] == 1
        assert "Invalid email/phone or password." in (fail_res["reason"] or "")
        assert "WrongPassword-ShouldFail!" not in (fail_res["reason"] or "")
        assert len(sent_emails) == 1
        assert sent_emails[0][0] == "admin-alerts@matsya.app"
        assert "FAILED" in sent_emails[0][1]
        assert "Invalid email/phone or password." in sent_emails[0][2]
        assert "WrongPassword-ShouldFail!" not in sent_emails[0][2]
        assert monitor_password not in sent_emails[0][2]

        # 3. Immediate second failure respects cooldown (no spam!)
        fail_res_2 = run_synthetic_login_check_inprocess(password="WrongPassword-ShouldFail!")
        assert fail_res_2["consecutive_failures"] == 2
        assert len(sent_emails) == 1

        # 4. Recovery sends RECOVERED email
        rec_res = run_synthetic_login_check_inprocess()
        assert rec_res["ok"] is True
        assert rec_res["consecutive_failures"] == 0
        assert len(sent_emails) == 2
        assert "RECOVERED" in sent_emails[1][1]


def test_synthetic_check_endpoint_requires_secret_or_super_admin(monkeypatch):
    client = TestClient(app)
    monitor_email = "synthetic-endpoint@matsya.app"
    monitor_password = "SynthEndpoint-Strong-Password-88!"
    register_and_verify(client, email=monitor_email, password=monitor_password, name="Synthetic Endpoint")

    monkeypatch.setenv("SYNTHETIC_LOGIN_EMAIL", monitor_email)
    monkeypatch.setenv("SYNTHETIC_LOGIN_PASSWORD", monitor_password)
    monkeypatch.setenv("SYNTHETIC_MONITOR_SECRET", "super-secret-monitor-token")

    # Unauthenticated -> 401
    assert client.post("/api/health/synthetic-check").status_code == 401

    # Regular user -> 403
    _u, user_token = register_and_verify(client, email="regular-i1@example.com")
    assert (
        client.post(
            "/api/health/synthetic-check",
            headers={"Authorization": f"Bearer {user_token}"},
        ).status_code
        == 403
    )

    # Valid X-Monitor-Secret -> 200 ok
    res = client.post(
        "/api/health/synthetic-check",
        headers={"X-Monitor-Secret": "super-secret-monitor-token"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["ok"] is True

    # SUPER_ADMIN JWT -> 200 ok
    _admin, admin_token = register_and_verify(client, email="admin-i1@example.com", role=UserRole.SUPER_ADMIN)
    res_admin = client.post(
        "/api/health/synthetic-check",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res_admin.status_code == 200
    assert res_admin.json()["ok"] is True
