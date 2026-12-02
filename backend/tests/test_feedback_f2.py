"""Tests for F2: User feedback DB migration, persistence, support email notification, and RBAC."""
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from app.core.brand import get_support_email
from app.db.models import UserFeedback
from app.db.session import SessionLocal
from app.main import app
from app.models.user_models import UserRole
from app.services.email import EmailDelivery
from tests.auth_helpers import register_and_verify


class _CaptureTransport:
    def __init__(self, status: str = "sent"):
        self.status = status
        self.calls: list[dict] = []

    def send(
        self,
        to_address: str,
        subject: str,
        body: str,
        html_body: str | None = None,
        reply_to: str | None = None,
    ) -> EmailDelivery:
        self.calls.append(
            {
                "to": to_address,
                "subject": subject,
                "body": body,
                "html": html_body,
                "reply_to": reply_to,
            }
        )
        return EmailDelivery(self.status, provider="test")


def test_alembic_0010_user_feedback_upgrade_and_downgrade(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "feedback_migration.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "0010_user_feedback")
    engine = create_engine(db_url)
    insp = inspect(engine)
    assert "user_feedback" in insp.get_table_names()
    cols = {c["name"] for c in insp.get_columns("user_feedback")}
    assert {
        "id",
        "user_id",
        "rating",
        "message",
        "contact",
        "page_path",
        "language",
        "email_delivery_status",
        "created_at",
    }.issubset(cols)
    engine.dispose()

    command.downgrade(alembic_cfg, "0009_live_location_sos")
    engine = create_engine(db_url)
    insp = inspect(engine)
    assert "user_feedback" not in insp.get_table_names()
    engine.dispose()


def test_submit_anonymous_feedback_stores_in_db_and_emails_support(monkeypatch):
    transport = _CaptureTransport("sent")
    monkeypatch.setattr("app.services.email.get_email_transport", lambda: transport)

    client = TestClient(app)
    res = client.post(
        "/api/feedback",
        json={
            "rating": 5,
            "message": "The Veraval wave forecast was super clear today!",
            "contact": "fisher.ramesh@example.com",
            "page_path": "/dashboard",
            "language": "gu",
        },
    )
    assert res.status_code == 201, res.text
    data = res.json()
    assert data["rating"] == 5
    assert data["email_delivery_status"] == "queued"
    assert data["id"]

    db = SessionLocal()
    try:
        row = db.query(UserFeedback).filter(UserFeedback.id == data["id"]).first()
        assert row is not None
        assert row.user_id is None
        assert row.rating == 5
        assert row.message == "The Veraval wave forecast was super clear today!"
        assert row.contact == "fisher.ramesh@example.com"
        assert row.page_path == "/dashboard"
        assert row.language == "gu"
        assert row.email_delivery_status == "queued"
    finally:
        db.close()

    support_calls = [c for c in transport.calls if c["to"] == get_support_email()]
    assert len(support_calls) == 1
    sent = support_calls[0]
    assert sent["to"] == get_support_email()
    assert sent["reply_to"] == "fisher.ramesh@example.com"
    assert "5/5" in sent["subject"]
    assert "Veraval wave forecast" in sent["body"]
    assert sent["html"] and "Veraval wave forecast" in sent["html"]
    user_receipts = [c for c in transport.calls if c["to"] == "fisher.ramesh@example.com"]
    assert len(user_receipts) == 1


def test_submit_authenticated_feedback_links_user_and_handles_missing_contact(monkeypatch):
    transport = _CaptureTransport("sent")
    monkeypatch.setattr("app.services.email.get_email_transport", lambda: transport)

    client = TestClient(app)
    body, token = register_and_verify(client)
    headers = {"Authorization": f"Bearer {token}"}
    user = body["user"]

    res = client.post(
        "/api/feedback",
        headers=headers,
        json={
            "rating": 4,
            "message": "Map layers look great on mobile.",
            "page_path": "/map",
            "language": "en",
        },
    )
    assert res.status_code == 201, res.text
    fb_id = res.json()["id"]

    db = SessionLocal()
    try:
        row = db.query(UserFeedback).filter(UserFeedback.id == fb_id).first()
        assert row is not None
        assert row.user_id == user["id"]
        assert row.contact is None
    finally:
        db.close()

    support_calls = [c for c in transport.calls if c["to"] == get_support_email()]
    assert len(support_calls) == 1
    assert support_calls[0]["reply_to"] == user["email"]
    assert user["email"] in support_calls[0]["body"]
    user_receipts = [c for c in transport.calls if c["to"] == user["email"] and "feedback" in c["subject"].lower()]
    assert len(user_receipts) == 1


def test_feedback_validation_and_email_failure_resilience(monkeypatch):
    client = TestClient(app)

    bad_rating = client.post("/api/feedback", json={"rating": 6, "message": "Too high rating"})
    assert bad_rating.status_code == 422

    blank_msg = client.post("/api/feedback", json={"rating": 3, "message": "   "})
    assert blank_msg.status_code == 422

    class _ExplodingTransport:
        def send(self, *args, **kwargs):
            raise RuntimeError("Resend timeout")

    monkeypatch.setattr("app.services.email.get_email_transport", lambda: _ExplodingTransport())
    res = client.post(
        "/api/feedback",
        json={"rating": 2, "message": "GPS took a few seconds to lock."},
    )
    assert res.status_code == 201
    assert res.json()["email_delivery_status"] == "queued"

    db = SessionLocal()
    try:
        row = db.query(UserFeedback).filter(UserFeedback.id == res.json()["id"]).first()
        assert row is not None
        assert row.email_delivery_status == "queued"
    finally:
        db.close()


def test_list_feedback_requires_admin(monkeypatch):
    client = TestClient(app)
    assert client.get("/api/feedback").status_code == 401

    _, fisher_token = register_and_verify(client)
    assert client.get("/api/feedback", headers={"Authorization": f"Bearer {fisher_token}"}).status_code == 403

    _, admin_token = register_and_verify(client, role=UserRole.SUPER_ADMIN)
    res = client.get("/api/feedback", headers={"Authorization": f"Bearer {admin_token}"})
    assert res.status_code == 200
    assert isinstance(res.json(), list)
