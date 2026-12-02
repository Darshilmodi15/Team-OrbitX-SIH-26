"""Post-outage outreach helper: list users who tried to sign up or log in during a time window
and did NOT receive an OTP email (I6).

Read-only script — never sends emails, never modifies the database, never outputs OTPs or passwords.

Examples:
    cd backend
    python -m scripts.list_unverified_otps --hours 24
    python -m scripts.list_unverified_otps --from 2026-12-02T09:00:00+05:30 --to 2026-12-02T13:00:00+05:30 --format csv
    python -m scripts.list_unverified_otps --from 2026-12-02T00:00:00Z --format json --output affected_users.json
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import io
import json
import sys
from typing import Iterable, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import EmailOutbox, EmailVerificationOTP, FailedLoginEvent, User
from app.db.session import SessionLocal


@dataclass
class AffectedUserRecord:
    user_id: str
    name: str
    email: str
    preferred_language: str
    created_at: str
    latest_attempt_at: str
    attempt_type: str
    otp_delivery_status: str
    last_error: Optional[str]


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_timestamp(raw: str) -> datetime:
    cleaned = raw.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    parsed = datetime.fromisoformat(cleaned)
    return _ensure_utc(parsed)


def _is_otp_outbox_row(row: EmailOutbox) -> bool:
    key = (row.idempotency_key or "").lower()
    subj = (row.subject or "").lower()
    if key.startswith("otp:") or "otp" in key or "verify" in key:
        return True
    if row.category == "security" and (
        "verification" in subj or "verify" in subj or "otp" in subj or "कोड" in subj or "કોડ" in subj
    ):
        return True
    return False


def find_users_without_otp_email(
    db: Session,
    *,
    window_start: datetime,
    window_end: datetime,
) -> tuple[list[AffectedUserRecord], dict[str, int]]:
    """Find unverified users who attempted signup or login during [window_start, window_end]
    without a successfully delivered ('sent') OTP email."""
    start_utc = _ensure_utc(window_start)
    end_utc = _ensure_utc(window_end)

    # 1. Users who signed up in window and are still unverified
    signup_users = (
        db.query(User)
        .filter(
            User.is_active.is_(True),
            User.email_verified.is_(False),
            User.email.isnot(None),
            User.created_at >= start_utc,
            User.created_at <= end_utc,
        )
        .all()
    )

    # 2. Users who had a verification OTP created in window (covers signup + unverified login retries + resends)
    otp_rows = (
        db.query(EmailVerificationOTP)
        .filter(
            EmailVerificationOTP.created_at >= start_utc,
            EmailVerificationOTP.created_at <= end_utc,
        )
        .order_by(EmailVerificationOTP.created_at.desc())
        .all()
    )
    otp_latest_by_uid: dict[str, datetime] = {}
    for otp in otp_rows:
        ts = _ensure_utc(otp.created_at)
        if otp.user_id not in otp_latest_by_uid or ts > otp_latest_by_uid[otp.user_id]:
            otp_latest_by_uid[otp.user_id] = ts

    candidate_by_id: dict[str, User] = {u.id: u for u in signup_users}
    missing_uids = [uid for uid in otp_latest_by_uid if uid not in candidate_by_id]
    if missing_uids:
        extra_users = (
            db.query(User)
            .filter(
                User.id.in_(missing_uids),
                User.is_active.is_(True),
                User.email_verified.is_(False),
                User.email.isnot(None),
            )
            .all()
        )
        for u in extra_users:
            candidate_by_id[u.id] = u

    # 3. Inspect EmailOutbox during window (+ 15 min grace after window_end for delayed retries)
    grace_end = end_utc + timedelta(minutes=15)
    outbox_rows = (
        db.query(EmailOutbox)
        .filter(
            EmailOutbox.created_at >= start_utc,
            EmailOutbox.created_at <= grace_end,
        )
        .order_by(EmailOutbox.created_at.desc())
        .all()
    )
    otp_outbox_by_email: dict[str, list[EmailOutbox]] = {}
    for row in outbox_rows:
        if not _is_otp_outbox_row(row):
            continue
        addr = (row.to_address or "").strip().lower()
        if addr:
            otp_outbox_by_email.setdefault(addr, []).append(row)

    affected: list[AffectedUserRecord] = []
    for uid, user in candidate_by_id.items():
        email = (user.email or "").strip()
        if not email:
            continue
        email_key = email.lower()
        matching_outbox = otp_outbox_by_email.get(email_key, [])

        # Exclude anyone whose OTP email actually succeeded ('sent')
        if any(r.status == "sent" for r in matching_outbox):
            continue

        created_utc = _ensure_utc(user.created_at)
        signed_up_in_window = start_utc <= created_utc <= end_utc
        otp_attempt_ts = otp_latest_by_uid.get(uid)
        latest_attempt = otp_attempt_ts if otp_attempt_ts and otp_attempt_ts > created_utc else created_utc
        attempt_type = "signup" if signed_up_in_window else "login_or_resend"

        if matching_outbox:
            latest_outbox = matching_outbox[0]
            delivery_status = latest_outbox.status
            last_error = latest_outbox.last_error
        else:
            delivery_status = "none_enqueued"
            last_error = None

        affected.append(
            AffectedUserRecord(
                user_id=user.id,
                name=user.name or "",
                email=email,
                preferred_language=user.preferred_language or "en",
                created_at=created_utc.isoformat(),
                latest_attempt_at=latest_attempt.isoformat(),
                attempt_type=attempt_type,
                otp_delivery_status=delivery_status,
                last_error=last_error,
            )
        )

    affected.sort(key=lambda r: r.latest_attempt_at, reverse=True)

    # 4. Also count failed login attempts due to verification/storage issues during the outage window
    failed_login_counts = {
        "failed_logins_unverified_in_window": (
            db.query(func.count(FailedLoginEvent.id))
            .filter(
                FailedLoginEvent.created_at >= start_utc,
                FailedLoginEvent.created_at <= end_utc,
                FailedLoginEvent.reason_code == "EMAIL_VERIFICATION_REQUIRED",
            )
            .scalar()
            or 0
        ),
        "failed_logins_storage_unavailable_in_window": (
            db.query(func.count(FailedLoginEvent.id))
            .filter(
                FailedLoginEvent.created_at >= start_utc,
                FailedLoginEvent.created_at <= end_utc,
                FailedLoginEvent.reason_code == "STORAGE_UNAVAILABLE",
            )
            .scalar()
            or 0
        ),
    }

    return affected, failed_login_counts


def format_output(
    records: Iterable[AffectedUserRecord],
    *,
    fmt: str,
    window_start: datetime,
    window_end: datetime,
    failed_login_counts: dict[str, int],
) -> str:
    items = list(records)
    if fmt == "json":
        return json.dumps(
            {
                "window_start": _ensure_utc(window_start).isoformat(),
                "window_end": _ensure_utc(window_end).isoformat(),
                "affected_count": len(items),
                "outage_login_signals": failed_login_counts,
                "users": [asdict(r) for r in items],
            },
            indent=2,
        )

    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.DictWriter(
            buf,
            fieldnames=[
                "user_id",
                "name",
                "email",
                "preferred_language",
                "attempt_type",
                "latest_attempt_at",
                "otp_delivery_status",
                "last_error",
            ],
        )
        writer.writeheader()
        for r in items:
            row = asdict(r)
            row.pop("created_at", None)
            writer.writerow(row)
        return buf.getvalue()

    # Human-readable table
    lines = [
        f"Window: {_ensure_utc(window_start).isoformat()} -> {_ensure_utc(window_end).isoformat()}",
        f"Affected users without delivered OTP email: {len(items)}",
        (
            f"Window login failure signals: "
            f"EMAIL_VERIFICATION_REQUIRED={failed_login_counts.get('failed_logins_unverified_in_window', 0)}, "
            f"STORAGE_UNAVAILABLE={failed_login_counts.get('failed_logins_storage_unavailable_in_window', 0)}"
        ),
        "",
    ]
    if not items:
        lines.append("No affected users found in this time window.")
        return "\n".join(lines) + "\n"

    header = f"{'EMAIL':<32} {'NAME':<20} {'LANG':<5} {'TYPE':<16} {'OTP_STATUS':<15} {'LATEST_ATTEMPT_UTC'}"
    lines.append(header)
    lines.append("-" * len(header))
    for r in items:
        lines.append(
            f"{r.email:<32} {r.name[:19]:<20} {r.preferred_language:<5} "
            f"{r.attempt_type:<16} {r.otp_delivery_status:<15} {r.latest_attempt_at}"
        )
        if r.last_error:
            lines.append(f"    last_error: {r.last_error}")
    return "\n".join(lines) + "\n"


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="List users who tried to sign up or log in during a time window and did not receive an OTP email."
    )
    parser.add_argument("--from", dest="start", help="Window start ISO timestamp (UTC or with offset, e.g. 2026-12-02T09:00:00+05:30)")
    parser.add_argument("--to", dest="end", help="Window end ISO timestamp (defaults to now UTC)")
    parser.add_argument("--hours", type=float, default=None, help="Look back N hours from --to/now (used when --from is omitted; default 24)")
    parser.add_argument("--format", choices=("table", "csv", "json"), default="table", help="Output format")
    parser.add_argument("--output", help="Optional path to write output file instead of stdout")

    args = parser.parse_args(argv)
    end_dt = parse_timestamp(args.end) if args.end else datetime.now(timezone.utc)
    if args.start:
        start_dt = parse_timestamp(args.start)
    else:
        lookback = args.hours if args.hours is not None else 24.0
        start_dt = end_dt - timedelta(hours=max(0.01, lookback))

    if start_dt > end_dt:
        print("Error: --from timestamp must be earlier than --to timestamp.", file=sys.stderr)
        return 2

    db = SessionLocal()
    try:
        records, signals = find_users_without_otp_email(db, window_start=start_dt, window_end=end_dt)
    finally:
        db.close()

    rendered = format_output(
        records,
        fmt=args.format,
        window_start=start_dt,
        window_end=end_dt,
        failed_login_counts=signals,
    )
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(rendered)
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
