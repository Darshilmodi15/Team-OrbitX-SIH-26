"""Comprehensive tests for G1: Founder follow-up email job, daily cap, kill-switch, and Resend webhooks."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from app.db.models import Conversation, User
from app.db.session import SessionLocal
from app.main import app
from app.models.user_models import UserRole
from app.services.email import EmailDelivery
from app.services.founder_email import (
    DEFAULT_FOUNDER_EMAIL_ADDRESS,
    DEFAULT_FOUNDER_EMAIL_FROM,
    run_founder_email_batch,
)
from tests.auth_helpers import register_and_verify


class _RecordingTransport:
    def __init__(self, status: str = "sent"):
        self.status = status
        self.messages: list[dict] = []

    def send(
        self,
        to_address: str,
        subject: str,
        body: str,
        html_body: str | None = None,
        reply_to: str | None = None,
        from_address: str | None = None,
    ) -> EmailDelivery:
        self.messages.append(
            {
                "to": to_address,
                "subject": subject,
                "body": body,
                "html": html_body,
                "reply_to": reply_to,
                "from": from_address,
            }
        )
        return EmailDelivery(self.status, provider="resend")


def _make_user(
    db,
    *,
    name: str = "Ramesh Koli",
    email: str | None = None,
    role: str = "USER",
    is_active: bool = True,
    email_verified: bool = True,
    email_verified_at: datetime | None = None,
    founder_email_sent_at: datetime | None = None,
    email_opted_out: bool = False,
) -> User:
    uid = str(uuid.uuid4())
    user = User(
        id=uid,
        name=name,
        email=email or f"founder-test-{uid[:8]}@example.com",
        password_hash="x",
        password_salt="y",
        preferred_language="en",
        role=role,
        is_active=is_active,
        email_verified=email_verified,
        email_verified_at=email_verified_at,
        founder_email_sent_at=founder_email_sent_at,
        email_opted_out=email_opted_out,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _sign_svix(raw_body: bytes, secret_b64: str, svix_id: str, ts: int) -> dict[str, str]:
    key = base64.b64decode(secret_b64)
    msg = f"{svix_id}.{ts}.{raw_body.decode('utf-8')}".encode("utf-8")
    sig = base64.b64encode(hmac.new(key, msg, hashlib.sha256).digest()).decode("ascii")
    return {
        "svix-id": svix_id,
        "svix-timestamp": str(ts),
        "svix-signature": f"v1,{sig}",
    }


def test_alembic_0011_founder_email_upgrade_and_downgrade(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "founder_migration.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(cfg, "0011_founder_email")
    eng = create_engine(db_url)
    cols = {c["name"] for c in inspect(eng).get_columns("users")}
    assert {"founder_email_sent_at", "email_opted_out", "email_opt_out_reason"}.issubset(cols)
    eng.dispose()

    command.downgrade(cfg, "0010_user_feedback")
    eng = create_engine(db_url)
    cols_after = {c["name"] for c in inspect(eng).get_columns("users")}
    assert "founder_email_sent_at" not in cols_after
    assert "email_opted_out" not in cols_after
    assert "email_opt_out_reason" not in cols_after
    eng.dispose()


def test_founder_email_eligibility_template_and_idempotency(monkeypatch):
    monkeypatch.setenv("FOUNDER_EMAIL_ENABLED", "true")
    monkeypatch.setenv("FOUNDER_EMAIL_DAILY_CAP", "50")
    monkeypatch.delenv("FOUNDER_EMAIL_FROM", raising=False)
    monkeypatch.delenv("FOUNDER_EMAIL_REPLY_TO", raising=False)

    now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    db = SessionLocal()
    try:
        # Clean pre-existing founder email timestamps for deterministic test isolation
        db.query(User).update({User.founder_email_sent_at: None})
        db.commit()

        eligible = _make_user(
            db,
            name="Asha Patel",
            email_verified=True,
            email_verified_at=now - timedelta(hours=30),
        )
        _make_user(
            db,
            name="Unverified User",
            email_verified=False,
            email_verified_at=now - timedelta(hours=30),
        )
        _make_user(
            db,
            name="Too Recent",
            email_verified=True,
            email_verified_at=now - timedelta(hours=10),
        )
        _make_user(
            db,
            name="Too Old",
            email_verified=True,
            email_verified_at=now - timedelta(hours=60),
        )
        _make_user(
            db,
            name="Opted Out",
            email_verified=True,
            email_verified_at=now - timedelta(hours=30),
            email_opted_out=True,
        )
        _make_user(
            db,
            name="Portal Admin",
            role="SUPER_ADMIN",
            email_verified=True,
            email_verified_at=now - timedelta(hours=30),
        )

        transport = _RecordingTransport("sent")
        result = run_founder_email_batch(db, now=now, transport=transport)
        assert result.enabled is True
        assert result.sent_count == 1
        assert result.sent_user_ids == [eligible.id]

        assert len(transport.messages) == 1
        sent = transport.messages[0]
        assert sent["to"] == eligible.email
        assert sent["from"] == DEFAULT_FOUNDER_EMAIL_FROM
        assert sent["reply_to"] == DEFAULT_FOUNDER_EMAIL_ADDRESS
        assert sent["html"] is None  # Strictly plain text, no HTML / tracking pixel
        assert sent["subject"] == "How is Matsya working for you?"
        assert sent["body"].startswith("Hi Asha,\n\nI'm Darshil.")
        assert 'reply "stop" and I won\'t write again.' in sent["body"]
        assert "Founder, Matsya (powered by ORCA)" in sent["body"]

        db.refresh(eligible)
        assert eligible.founder_email_sent_at is not None

        # Second run must never double-email the same user
        second = run_founder_email_batch(db, now=now + timedelta(minutes=5), transport=transport)
        assert second.sent_count == 0
        assert len(transport.messages) == 1
    finally:
        db.close()


def test_founder_email_daily_cap_activity_priority_and_kill_switch(monkeypatch):
    now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    db = SessionLocal()
    try:
        db.query(User).update({User.founder_email_sent_at: None})
        db.commit()

        u_idle_1 = _make_user(
            db,
            name="Idle One",
            email_verified=True,
            email_verified_at=now - timedelta(hours=36),
        )
        u_idle_2 = _make_user(
            db,
            name="Idle Two",
            email_verified=True,
            email_verified_at=now - timedelta(hours=35),
        )
        u_active = _make_user(
            db,
            name="Active Fisher",
            email_verified=True,
            email_verified_at=now - timedelta(hours=26),
        )
        # Give u_active a conversation so engagement prioritization puts them first
        db.add(
            Conversation(
                id=str(uuid.uuid4()),
                user_id=u_active.id,
                title="Wave check",
                created_at=now - timedelta(hours=20),
                updated_at=now - timedelta(hours=20),
            )
        )
        db.commit()

        # 1. Kill switch OFF -> sends 0
        monkeypatch.setenv("FOUNDER_EMAIL_ENABLED", "false")
        monkeypatch.setenv("FOUNDER_EMAIL_DAILY_CAP", "2")
        transport = _RecordingTransport("sent")
        disabled_res = run_founder_email_batch(db, now=now, transport=transport)
        assert disabled_res.enabled is False
        assert disabled_res.sent_count == 0
        assert len(transport.messages) == 0

        # 2. Kill switch ON with cap=2 -> sends active user first + oldest idle user, stops at 2
        monkeypatch.setenv("FOUNDER_EMAIL_ENABLED", "true")
        res1 = run_founder_email_batch(db, now=now, transport=transport)
        assert res1.sent_count == 2
        assert res1.sent_user_ids[0] == u_active.id
        assert res1.sent_user_ids[1] == u_idle_1.id

        # 3. Running again within 24h honors DB-backed daily cap -> sends 0 even though u_idle_2 is eligible
        res2 = run_founder_email_batch(db, now=now + timedelta(hours=1), transport=transport)
        assert res2.sent_last_24h == 2
        assert res2.remaining_quota == 0
        assert res2.sent_count == 0
        assert len(transport.messages) == 2

        db.refresh(u_idle_2)
        assert u_idle_2.founder_email_sent_at is None
    finally:
        db.close()


def test_resend_bounce_complaint_and_stop_webhooks_with_signature_verification(monkeypatch):
    raw_secret = base64.b64encode(b"matsya-test-webhook-secret-32b!!").decode("ascii")
    monkeypatch.setenv("RESEND_WEBHOOK_SECRET", f"whsec_{raw_secret}")
    monkeypatch.setenv("APP_ENV", "production")

    db = SessionLocal()
    try:
        bounced = _make_user(db, name="Bounce User", email="bounce@example.com")
        complained = _make_user(db, name="Complaint User", email="complaint@example.com")
        stopped = _make_user(db, name="Stop User", email="stopme@example.com")
    finally:
        db.close()

    client = TestClient(app)
    now_ts = int(datetime.now(timezone.utc).timestamp())

    # 1. Invalid signature rejected with 401
    bad_payload = json.dumps({"type": "email.bounced", "data": {"to": ["bounce@example.com"]}}).encode()
    res_bad = client.post(
        "/api/webhooks/resend",
        content=bad_payload,
        headers={
            "Content-Type": "application/json",
            "svix-id": "msg_bad",
            "svix-timestamp": str(now_ts),
            "svix-signature": "v1,invalidSignature==",
        },
    )
    assert res_bad.status_code == 401

    # 2. Valid email.bounced webhook opts out bounced user permanently
    bounce_body = json.dumps({"type": "email.bounced", "data": {"to": ["bounce@example.com"]}}).encode()
    headers = {"Content-Type": "application/json", **_sign_svix(bounce_body, raw_secret, "msg_1", now_ts)}
    res_bounce = client.post("/api/webhooks/resend", content=bounce_body, headers=headers)
    assert res_bounce.status_code == 200
    assert res_bounce.json()["action"] == "resend_bounced"
    assert res_bounce.json()["updated"] == 1

    # 3. Valid email.complained webhook opts out complaining user permanently
    comp_body = json.dumps({"type": "email.complained", "data": {"to": ["Complaint User <complaint@example.com>"]}}).encode()
    headers = {"Content-Type": "application/json", **_sign_svix(comp_body, raw_secret, "msg_2", now_ts)}
    res_comp = client.post("/api/webhooks/resend", content=comp_body, headers=headers)
    assert res_comp.status_code == 200
    assert res_comp.json()["action"] == "resend_complained"
    assert res_comp.json()["updated"] == 1

    # 4. Valid email.received with "stop" opts out sender
    stop_body = json.dumps(
        {"type": "email.received", "data": {"from": "stopme@example.com", "subject": "Re: How is Matsya", "text": "stop"}}
    ).encode()
    headers = {"Content-Type": "application/json", **_sign_svix(stop_body, raw_secret, "msg_3", now_ts)}
    res_stop = client.post("/api/webhooks/resend", content=stop_body, headers=headers)
    assert res_stop.status_code == 200
    assert res_stop.json()["action"] == "user_stop"
    assert res_stop.json()["updated"] == 1

    db = SessionLocal()
    try:
        for uid, expected_reason in (
            (bounced.id, "resend_bounced"),
            (complained.id, "resend_complained"),
            (stopped.id, "user_stop"),
        ):
            refreshed = db.query(User).filter(User.id == uid).first()
            assert refreshed is not None
            assert refreshed.email_opted_out is True
            assert refreshed.email_opt_out_reason == expected_reason
    finally:
        db.close()

    # 5. Missing secret in production fails closed with 503
    monkeypatch.delenv("RESEND_WEBHOOK_SECRET", raising=False)
    res_missing = client.post("/api/webhooks/resend", content=bounce_body, headers={"Content-Type": "application/json"})
    assert res_missing.status_code == 503


def test_user_self_opt_out_and_admin_cron_endpoints(monkeypatch):
    monkeypatch.setenv("FOUNDER_EMAIL_CRON_SECRET", "super-cron-token-123")
    monkeypatch.setenv("FOUNDER_EMAIL_ENABLED", "false")

    client = TestClient(app)
    body, fisher_token = register_and_verify(client)
    fisher_headers = {"Authorization": f"Bearer {fisher_token}"}
    fisher_id = body["user"]["id"]

    # User self opt-out
    pref_res = client.patch(
        "/api/user/email-preferences",
        headers=fisher_headers,
        json={"email_opted_out": True},
    )
    assert pref_res.status_code == 200
    assert pref_res.json()["email_opted_out"] is True

    db = SessionLocal()
    try:
        user_row = db.query(User).filter(User.id == fisher_id).first()
        assert user_row is not None
        assert user_row.email_opted_out is True
        assert user_row.email_opt_out_reason == "user_settings"
    finally:
        db.close()

    # Fisher cannot run admin job
    assert client.post("/api/admin/founder-emails/run", headers=fisher_headers).status_code == 403

    # Cron secret CAN trigger dry-run cleanly
    cron_res = client.post(
        "/api/admin/founder-emails/run?dry_run=true",
        headers={"X-Cron-Secret": "super-cron-token-123"},
    )
    assert cron_res.status_code == 200
    assert cron_res.json()["dry_run"] is True

    # SUPER_ADMIN can manually opt out an address
    _, admin_token = register_and_verify(client, role=UserRole.SUPER_ADMIN)
    opt_res = client.post(
        "/api/admin/founder-emails/opt-out",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"email": body["user"]["email"], "reason": "user_stop"},
    )
    assert opt_res.status_code == 200
    assert opt_res.json()["opted_out"] is True
    assert opt_res.json()["updated"] == 1
