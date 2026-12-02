"""Tests for H1: Durable email outbox, background worker retries/dedupe/rate-limits, sandbox mode, and preferences."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from app.db.models import EmailOutbox
from app.db.session import SessionLocal
from app.main import app
from app.models.user_models import UserRole
from app.services.email import EmailDelivery
from app.services.notifications.outbox import (
    CATEGORY_HOURLY_LIMITS,
    EmailCategory,
    enqueue_email,
    process_outbox_batch,
    update_user_preferences,
)
from tests.auth_helpers import register_and_verify


class _StubTransport:
    def __init__(self, outcomes: list[str] | None = None):
        self.outcomes = list(outcomes or ["sent"])
        self.calls: list[dict] = []

    def send(
        self,
        to_address: str,
        subject: str,
        body: str,
        html_body: str | None = None,
        reply_to: str | None = None,
        from_address: str | None = None,
    ) -> EmailDelivery:
        self.calls.append(
            {
                "to": to_address,
                "subject": subject,
                "body": body,
                "html": html_body,
                "reply_to": reply_to,
                "from": from_address,
            }
        )
        status = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        return EmailDelivery(status, reason="stub_fail" if status == "failed" else None, provider="stub")


def test_alembic_0012_notifications_outbox_upgrade_and_downgrade(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "outbox_mig.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(cfg, "0012_notifications_outbox")
    eng = create_engine(db_url)
    insp = inspect(eng)
    tables = set(insp.get_table_names())
    assert {"email_outbox", "chat_misuse_logs", "user_notification_reads"}.issubset(tables)
    pref_cols = {c["name"] for c in insp.get_columns("notification_preferences")}
    assert {"product_emails_enabled", "browser_chat_notifications_enabled"}.issubset(pref_cols)
    sess_cols = {c["name"] for c in insp.get_columns("device_sessions")}
    assert {"browser_name", "os_name", "approx_location"}.issubset(sess_cols)
    eng.dispose()

    command.downgrade(cfg, "0011_founder_email")
    eng = create_engine(db_url)
    tables_after = set(inspect(eng).get_table_names())
    assert "email_outbox" not in tables_after
    assert "chat_misuse_logs" not in tables_after
    assert "user_notification_reads" not in tables_after
    eng.dispose()


def test_outbox_deduplication_retries_backoff_and_dead_letter():
    db = SessionLocal()
    try:
        db.query(EmailOutbox).delete()
        db.commit()

        key = f"dedupe-{uuid.uuid4()}"
        first = enqueue_email(
            db,
            category=EmailCategory.TRANSACTIONAL,
            to_address="fisher@example.com",
            subject="Receipt",
            text_body="Body",
            idempotency_key=key,
            max_attempts=2,
        )
        second = enqueue_email(
            db,
            category=EmailCategory.TRANSACTIONAL,
            to_address="fisher@example.com",
            subject="Receipt",
            text_body="Body",
            idempotency_key=key,
            max_attempts=2,
        )
        assert first.id == second.id

        # First attempt fails -> retried with backoff
        now = datetime.now(timezone.utc) + timedelta(seconds=1)
        failing = _StubTransport(["failed", "failed"])
        r1 = process_outbox_batch(db, now=now, transport=failing)
        assert r1.retried == 1
        assert r1.dead == 0

        # Immediately re-running before backoff expires processes 0
        r_early = process_outbox_batch(db, now=now + timedelta(seconds=5), transport=failing)
        assert r_early.processed == 0

        # After backoff window, 2nd failure reaches max_attempts -> dead
        r2 = process_outbox_batch(db, now=now + timedelta(seconds=60), transport=failing)
        assert r2.dead == 1
        db.refresh(first)
        assert first.status == "dead"
        assert first.attempts == 2
    finally:
        db.close()


def test_outbox_rate_limits_and_sandbox_modes(monkeypatch):
    db = SessionLocal()
    try:
        db.query(EmailOutbox).delete()
        db.commit()

        addr = f"rl-{uuid.uuid4().hex[:6]}@example.com"
        cap = CATEGORY_HOURLY_LIMITS[EmailCategory.PRODUCT.value]
        for idx in range(cap):
            row = enqueue_email(
                db,
                category=EmailCategory.PRODUCT,
                to_address=addr,
                subject=f"Tip {idx}",
                text_body="Hello",
            )
            assert row.status == "pending"

        # Next one exceeds hourly limit -> suppressed
        over = enqueue_email(
            db,
            category=EmailCategory.PRODUCT,
            to_address=addr,
            subject="Over limit",
            text_body="Hello",
        )
        assert over.status == "suppressed"
        assert over.last_error == "rate_limited"

        # Pure sandbox mode captures without hitting transport
        monkeypatch.setenv("EMAIL_SANDBOX_MODE", "true")
        monkeypatch.delenv("EMAIL_SANDBOX_REDIRECT_TO", raising=False)
        stub = _StubTransport(["sent"])
        res = process_outbox_batch(db, transport=stub)
        assert res.sandboxed == cap
        assert len(stub.calls) == 0

        # Sandbox redirect mode forwards to redirect inbox with rewritten subject
        monkeypatch.setenv("EMAIL_SANDBOX_REDIRECT_TO", "qa-sink@matsya.app")
        enqueue_email(
            db,
            category=EmailCategory.SECURITY,
            to_address="real-user@example.com",
            subject="Login alert",
            text_body="Details",
        )
        res_redir = process_outbox_batch(db, transport=stub)
        assert res_redir.sandboxed == 1
        assert len(stub.calls) == 1
        assert stub.calls[0]["to"] == "qa-sink@matsya.app"
        assert "[SANDBOX -> real-user@example.com]" in stub.calls[0]["subject"]
    finally:
        db.close()


def test_preferences_mute_product_emails_only_never_security_or_transactional():
    client = TestClient(app)
    body, token = register_and_verify(client)
    headers = {"Authorization": f"Bearer {token}"}
    user_id = body["user"]["id"]
    email = body["user"]["email"]

    # Default preferences
    get_res = client.get("/api/notifications/preferences", headers=headers)
    assert get_res.status_code == 200
    prefs = get_res.json()
    assert prefs["product_emails_enabled"] is True
    assert prefs["security_emails_enabled"] is True
    assert prefs["security_locked"] is True
    assert prefs["transactional_locked"] is True

    # Mute product emails via API
    patch_res = client.patch(
        "/api/notifications/preferences",
        headers=headers,
        json={"product_emails_enabled": False},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["product_emails_enabled"] is False
    assert patch_res.json()["security_emails_enabled"] is True

    db = SessionLocal()
    try:
        db.query(EmailOutbox).delete()
        db.commit()

        prod = enqueue_email(
            db,
            category=EmailCategory.PRODUCT,
            to_address=email,
            subject="Product news",
            text_body="New feature",
            user_id=user_id,
        )
        sec = enqueue_email(
            db,
            category=EmailCategory.SECURITY,
            to_address=email,
            subject="Security alert",
            text_body="New login",
            user_id=user_id,
        )
        tx = enqueue_email(
            db,
            category=EmailCategory.TRANSACTIONAL,
            to_address=email,
            subject="SOS receipt",
            text_body="Recorded",
            user_id=user_id,
        )
        assert prod.status == "suppressed"
        assert prod.last_error == "product_emails_muted"
        assert sec.status == "pending"
        assert tx.status == "pending"

        stub = _StubTransport(["sent"])
        drained = process_outbox_batch(db, transport=stub)
        assert drained.sent == 2
        assert {c["subject"] for c in stub.calls} == {"Security alert", "SOS receipt"}
    finally:
        db.close()

    # Admin outbox inspection endpoint requires SUPER_ADMIN
    assert client.get("/api/notifications/admin/outbox", headers=headers).status_code == 403
    _, admin_token = register_and_verify(client, role=UserRole.SUPER_ADMIN)
    admin_res = client.get(
        "/api/notifications/admin/outbox",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert admin_res.status_code == 200
    assert "items" in admin_res.json()


def test_concurrent_outbox_workers_never_send_duplicate_emails(tmp_path):
    """Regression test: concurrent BackgroundTasks + continuous worker loop must never double-send."""
    import threading
    import time
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.db.base import Base

    # Use a real file-backed DB so each thread gets an independent DB connection (unlike StaticPool :memory:)
    db_file = tmp_path / "outbox_concurrency.db"
    race_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(bind=race_engine)
    RaceSession = sessionmaker(autocommit=False, autoflush=False, bind=race_engine, expire_on_commit=False)

    sent_lock = threading.Lock()
    sent_calls: list[dict] = []
    errors: list[Exception] = []
    barrier = threading.Barrier(4)

    class _SlowTransport:
        def send(
            self,
            to_address,
            subject,
            body,
            html_body=None,
            reply_to=None,
            from_address=None,
            idempotency_key=None,
        ):
            time.sleep(0.05)
            with sent_lock:
                sent_calls.append({"to": to_address, "subject": subject, "idem": idempotency_key})
            return EmailDelivery("sent", provider="slow_stub")

    with RaceSession() as db:
        row = enqueue_email(
            db,
            category=EmailCategory.SECURITY,
            to_address="single-delivery@example.com",
            subject="New sign-in to your Matsya account",
            text_body="Login receipt",
        )
        row_id = row.id

    transport = _SlowTransport()
    results = []

    def _worker():
        worker_db = RaceSession()
        try:
            barrier.wait(timeout=5)
            res = process_outbox_batch(worker_db, transport=transport)
            results.append(res.sent)
        except Exception as exc:
            errors.append(exc)
        finally:
            worker_db.close()

    threads = [threading.Thread(target=_worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    race_engine.dispose()

    assert not errors, f"Worker errors: {errors}"
    assert len(sent_calls) == 1, f"Expected exactly 1 delivery, got {len(sent_calls)}"
    assert sum(results) == 1
    assert sent_calls[0]["idem"] == f"matsya-outbox-{row_id}"


def test_expired_processing_lease_is_reclaimed_and_delivered_once():
    """If a worker crashes mid-send, an expired 'processing' row is reclaimed and delivered once."""
    db = SessionLocal()
    try:
        db.query(EmailOutbox).delete()
        db.commit()
        now = datetime.now(timezone.utc)
        row = enqueue_email(
            db,
            category=EmailCategory.TRANSACTIONAL,
            to_address="lease-recovery@example.com",
            subject="Welcome to Matsya",
            text_body="Welcome",
        )
        row.status = "processing"
        row.next_attempt_at = now - timedelta(seconds=10)
        db.add(row)
        db.commit()

        stub = _StubTransport(["sent"])
        res = process_outbox_batch(db, now=now, transport=stub)
        assert res.sent == 1
        assert len(stub.calls) == 1
        db.refresh(row)
        assert row.status == "sent"
    finally:
        db.close()


def test_resend_transport_forwards_idempotency_key_header():
    """ResendEmailTransport must attach Idempotency-Key when provided."""
    from unittest.mock import patch
    from app.services.email import ResendEmailTransport

    captured: dict = {}

    class _OkResp:
        status_code = 200
        text = '{"id":"re_ok"}'

    def _fake_post(self, url, *, headers=None, json=None):
        captured["headers"] = dict(headers or {})
        return _OkResp()

    transport = ResendEmailTransport(api_key="re_test_12345", from_address="Matsya <noreply@matsya.app>")
    with patch("app.services.email.httpx.Client.post", new=_fake_post):
        delivery = transport.send(
            "fisher@example.com",
            "Welcome to Matsya",
            "Hello",
            idempotency_key="matsya-outbox-abc-123",
        )

    assert delivery.status == "sent"
    assert captured["headers"].get("Idempotency-Key") == "matsya-outbox-abc-123"
