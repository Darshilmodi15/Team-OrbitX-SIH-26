"""I6 tests: post-outage script listing users who tried signup/login without receiving an OTP email."""
from datetime import datetime, timedelta, timezone
import json
import uuid

from app.db.models import EmailOutbox, EmailVerificationOTP, FailedLoginEvent, User
from app.db.session import get_db_context
from scripts.list_unverified_otps import (
    find_users_without_otp_email,
    format_output,
    main,
    parse_timestamp,
)


def _make_user(db, *, email: str, name: str, verified: bool, created_at: datetime, lang: str = "gu") -> User:
    user = User(
        id=str(uuid.uuid4()),
        name=name,
        email=email,
        password_hash="hashed-not-plain",
        password_salt="salt-not-plain",
        preferred_language=lang,
        role="USER",
        email_verified=verified,
        is_active=True,
        created_at=created_at,
    )
    db.add(user)
    db.flush()
    return user


def test_lists_only_affected_unverified_users_without_sent_otp_in_window():
    now = datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc)
    window_start = now - timedelta(hours=2)
    window_end = now

    with get_db_context() as db:
        # 1. Affected signup: signed up during outage, outbox failed/dead
        u_failed = _make_user(db, email="failed-otp@example.com", name="Suresh", verified=False, created_at=now - timedelta(hours=1))
        db.add(
            EmailOutbox(
                id=str(uuid.uuid4()),
                idempotency_key=f"otp:{u_failed.id}:1",
                category="security",
                to_address=u_failed.email,
                from_address="Matsya <noreply@matsya.app>",
                subject="Matsya Email Verification Code",
                text_body="Code",
                status="dead",
                last_error="RESEND_HTTP_500",
                created_at=now - timedelta(hours=1),
            )
        )

        # 2. Affected unverified login retry: signed up yesterday, tried login during outage -> new OTP generated, none sent
        u_retry = _make_user(db, email="login-retry@example.com", name="Meena", verified=False, created_at=now - timedelta(days=1))
        db.add(
            EmailVerificationOTP(
                id=str(uuid.uuid4()),
                user_id=u_retry.id,
                email=u_retry.email,
                code_hash="hash-never-shown",
                expires_at=now + timedelta(minutes=10),
                created_at=now - timedelta(minutes=30),
            )
        )

        # 3. NOT affected: OTP email WAS delivered ('sent'), user just hasn't typed code yet
        u_sent = _make_user(db, email="received-otp@example.com", name="Received", verified=False, created_at=now - timedelta(minutes=45))
        db.add(
            EmailOutbox(
                id=str(uuid.uuid4()),
                idempotency_key=f"otp:{u_sent.id}:1",
                category="security",
                to_address=u_sent.email,
                from_address="Matsya <noreply@matsya.app>",
                subject="Matsya Email Verification Code",
                text_body="Code",
                status="sent",
                created_at=now - timedelta(minutes=45),
                sent_at=now - timedelta(minutes=44),
            )
        )

        # 4. NOT affected: already verified user
        _make_user(db, email="verified@example.com", name="Verified", verified=True, created_at=now - timedelta(minutes=20))

        # 5. NOT affected: outside time window (5 hours ago)
        _make_user(db, email="outside-window@example.com", name="Old", verified=False, created_at=now - timedelta(hours=5))

        # Outage login signal
        db.add(
            FailedLoginEvent(
                id=str(uuid.uuid4()),
                endpoint="login",
                reason_code="EMAIL_VERIFICATION_REQUIRED",
                identifier_masked="l***y@example.com",
                created_at=now - timedelta(minutes=30),
            )
        )
        db.flush()

        records, signals = find_users_without_otp_email(db, window_start=window_start, window_end=window_end)

    emails = [r.email for r in records]
    assert set(emails) == {"failed-otp@example.com", "login-retry@example.com"}

    by_email = {r.email: r for r in records}
    assert by_email["failed-otp@example.com"].attempt_type == "signup"
    assert by_email["failed-otp@example.com"].otp_delivery_status == "dead"
    assert by_email["failed-otp@example.com"].last_error == "RESEND_HTTP_500"
    assert by_email["login-retry@example.com"].attempt_type == "login_or_resend"
    assert by_email["login-retry@example.com"].otp_delivery_status == "none_enqueued"
    assert signals["failed_logins_unverified_in_window"] == 1

    # Verify JSON, CSV, and table formatters never leak hashes/secrets
    json_text = format_output(records, fmt="json", window_start=window_start, window_end=window_end, failed_login_counts=signals)
    parsed = json.loads(json_text)
    assert parsed["affected_count"] == 2
    assert "hash-never-shown" not in json_text
    assert "hashed-not-plain" not in json_text

    csv_text = format_output(records, fmt="csv", window_start=window_start, window_end=window_end, failed_login_counts=signals)
    assert "failed-otp@example.com" in csv_text
    assert "login-retry@example.com" in csv_text

    table_text = format_output(records, fmt="table", window_start=window_start, window_end=window_end, failed_login_counts=signals)
    assert "Affected users without delivered OTP email: 2" in table_text


def test_cli_parses_ist_timestamps_and_writes_output_file(tmp_path):
    ist_dt = parse_timestamp("2026-12-02T14:30:00+05:30")
    assert ist_dt == datetime(2026, 12, 2, 9, 0, 0, tzinfo=timezone.utc)

    out_file = tmp_path / "affected.json"
    code = main(
        [
            "--from",
            "2026-12-02T00:00:00+05:30",
            "--to",
            "2026-12-02T23:59:59+05:30",
            "--format",
            "json",
            "--output",
            str(out_file),
        ]
    )
    assert code == 0
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert "affected_count" in data
    assert "users" in data
