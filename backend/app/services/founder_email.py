"""Founder follow-up email service: 24-48h verified user batching, daily cap, and Resend webhooks."""
from __future__ import annotations

import asyncio
import base64
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr
import hashlib
import hmac
import logging
import os
import re
import threading
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import (
    ChatHistory,
    Conversation,
    MarineSnapshotRecord,
    User,
    UserLocation,
)
from app.db.session import SessionLocal
from app.services.email import EmailTransport, get_email_transport

logger = logging.getLogger(__name__)

DEFAULT_FOUNDER_EMAIL_ADDRESS = "darshil@matsya.app"
DEFAULT_FOUNDER_EMAIL_FROM = f"Darshil from Matsya <{DEFAULT_FOUNDER_EMAIL_ADDRESS}>"
DEFAULT_FOUNDER_DAILY_CAP = 50
DEFAULT_MIN_HOURS = 24
DEFAULT_MAX_HOURS = 48
DEFAULT_INTERVAL_HOURS = 6
WEBHOOK_TOLERANCE_SECONDS = 300

_STOP_REPLY_RE = re.compile(r"\b(stop|unsubscribe|opt[\s-]?out)\b", re.IGNORECASE)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, *, minimum: int, maximum: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        parsed = int(raw)
    except ValueError:
        return default
    return max(minimum, min(maximum, parsed))


def is_founder_email_enabled() -> bool:
    """Feature flag allowing instant kill-switch via FOUNDER_EMAIL_ENABLED=false."""
    return _env_bool("FOUNDER_EMAIL_ENABLED", default=False)


def get_founder_email_from() -> str:
    return os.getenv("FOUNDER_EMAIL_FROM", "").strip() or DEFAULT_FOUNDER_EMAIL_FROM


def get_founder_email_reply_to() -> str:
    return os.getenv("FOUNDER_EMAIL_REPLY_TO", "").strip() or DEFAULT_FOUNDER_EMAIL_ADDRESS


def get_founder_daily_cap() -> int:
    return _env_int("FOUNDER_EMAIL_DAILY_CAP", DEFAULT_FOUNDER_DAILY_CAP, minimum=1, maximum=500)


def get_founder_window_hours() -> tuple[int, int]:
    min_h = _env_int("FOUNDER_EMAIL_MIN_HOURS", DEFAULT_MIN_HOURS, minimum=1, maximum=168)
    max_h = _env_int("FOUNDER_EMAIL_MAX_HOURS", DEFAULT_MAX_HOURS, minimum=min_h + 1, maximum=336)
    return min_h, max_h


def is_activity_required() -> bool:
    return _env_bool("FOUNDER_EMAIL_REQUIRE_ACTIVITY", default=False)


def extract_first_name(full_name: str | None) -> str:
    cleaned = (full_name or "").strip()
    if not cleaned:
        return "there"
    token = cleaned.split()[0].strip(",.!?;:")
    return token or "there"


def render_founder_email(first_name: str) -> tuple[str, str]:
    """Plain-text founder feedback email using the exact founder template (no HTML or tracking pixels)."""
    subject = "How is Matsya working for you?"
    body = (
        f"Hi {first_name},\n\n"
        "I'm Darshil. I built Matsya with a small team of students, to give fishers one clear safety answer in their own language.\n\n"
        "I saw you signed up recently, and I wanted to say thanks and ask one question: what has been the most useful, or the most frustrating, part so far?\n\n"
        "Just reply to this email. I read every reply.\n\n"
        "Darshil Modi\n"
        "Founder, Matsya (powered by ORCA)\n\n"
        'If you would rather not get emails like this, reply "stop" and I won\'t write again.\n'
    )
    return subject, body


def _as_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc) if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _normalize_email_address(raw: str | None) -> str:
    if not raw:
        return ""
    _, addr = parseaddr(raw.strip())
    return (addr or raw).strip().lower()


def _user_has_product_activity(db: Session, user_id: str) -> bool:
    """True when the user has asked a question or saved/viewed map/marine data."""
    if db.query(Conversation.id).filter(Conversation.user_id == user_id).first() is not None:
        return True
    if db.query(ChatHistory.id).filter(ChatHistory.user_id == user_id).first() is not None:
        return True
    if db.query(UserLocation.id).filter(UserLocation.user_id == user_id).first() is not None:
        return True
    if db.query(MarineSnapshotRecord.id).filter(MarineSnapshotRecord.user_id == user_id).first() is not None:
        return True
    return False


@dataclass
class FounderEmailRunResult:
    enabled: bool
    dry_run: bool
    daily_cap: int
    sent_last_24h: int
    remaining_quota: int
    eligible_count: int = 0
    sent_count: int = 0
    failed_count: int = 0
    skipped_unconfigured: int = 0
    sent_user_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "dry_run": self.dry_run,
            "daily_cap": self.daily_cap,
            "sent_last_24h": self.sent_last_24h,
            "remaining_quota": self.remaining_quota,
            "eligible_count": self.eligible_count,
            "sent_count": self.sent_count,
            "failed_count": self.failed_count,
            "skipped_unconfigured": self.skipped_unconfigured,
        }


def _count_sent_last_24h(db: Session, now_utc: datetime) -> int:
    cutoff = now_utc - timedelta(hours=24)
    rows = (
        db.query(User.founder_email_sent_at)
        .filter(User.founder_email_sent_at.isnot(None))
        .all()
    )
    return sum(1 for (ts,) in rows if ts is not None and _as_utc(ts) >= cutoff)


def find_eligible_founder_email_users(
    db: Session,
    *,
    now: datetime | None = None,
    require_activity: bool | None = None,
) -> list[User]:
    """Find active, verified non-portal users verified 24-48h ago who haven't been emailed or opted out."""
    now_utc = _as_utc(now or datetime.now(timezone.utc))
    min_hours, max_hours = get_founder_window_hours()
    earliest = now_utc - timedelta(hours=max_hours)
    latest = now_utc - timedelta(hours=min_hours)
    must_have_activity = is_activity_required() if require_activity is None else require_activity

    candidates = (
        db.query(User)
        .filter(
            User.is_active.is_(True),
            User.role == "USER",
            User.email.isnot(None),
            User.email != "",
            User.email_verified.is_(True),
            User.email_verified_at.isnot(None),
            User.founder_email_sent_at.is_(None),
            User.email_opted_out.is_(False),
        )
        .all()
    )

    in_window: list[tuple[bool, datetime, User]] = []
    for user in candidates:
        verified_at = _as_utc(user.email_verified_at)
        if not (earliest <= verified_at <= latest):
            continue
        has_activity = _user_has_product_activity(db, user.id)
        if must_have_activity and not has_activity:
            continue
        # Prioritize users who have already asked a question or opened the map
        in_window.append((not has_activity, verified_at, user))

    in_window.sort(key=lambda item: (item[0], item[1]))
    return [user for _, _, user in in_window]


def run_founder_email_batch(
    db: Session,
    *,
    now: datetime | None = None,
    transport: EmailTransport | None = None,
    dry_run: bool = False,
) -> FounderEmailRunResult:
    """Execute one capped founder email pass, respecting FOUNDER_EMAIL_ENABLED and daily limits."""
    now_utc = _as_utc(now or datetime.now(timezone.utc))
    enabled = is_founder_email_enabled()
    daily_cap = get_founder_daily_cap()
    sent_last_24h = _count_sent_last_24h(db, now_utc)
    remaining_quota = max(0, daily_cap - sent_last_24h)

    result = FounderEmailRunResult(
        enabled=enabled,
        dry_run=dry_run,
        daily_cap=daily_cap,
        sent_last_24h=sent_last_24h,
        remaining_quota=remaining_quota,
    )

    if not enabled and not dry_run:
        return result

    eligible = find_eligible_founder_email_users(db, now=now_utc)
    result.eligible_count = len(eligible)

    if remaining_quota <= 0 or not eligible:
        return result

    batch = eligible[:remaining_quota]
    if dry_run:
        return result

    effective_transport = transport or get_email_transport()
    sender = get_founder_email_from()
    reply_to = get_founder_email_reply_to()

    for user in batch:
        first_name = extract_first_name(user.name)
        subject, body = render_founder_email(first_name)
        delivery = effective_transport.send(
            user.email,
            subject,
            body,
            html_body=None,  # Strictly plain text — no HTML or tracking pixels
            reply_to=reply_to,
            from_address=sender,
        )
        if delivery.status == "sent":
            user.founder_email_sent_at = now_utc
            db.add(user)
            db.commit()
            result.sent_count += 1
            result.sent_user_ids.append(user.id)
        elif delivery.status == "not_sent":
            result.skipped_unconfigured += 1
            break
        else:
            result.failed_count += 1

    logger.info(
        "founder_email_batch_completed eligible=%d sent=%d failed=%d remaining_quota=%d",
        result.eligible_count,
        result.sent_count,
        result.failed_count,
        max(0, remaining_quota - result.sent_count),
    )
    return result


def set_user_email_opt_out(
    db: Session,
    *,
    email: str | None = None,
    user_id: str | None = None,
    opted_out: bool = True,
    reason: str | None = None,
) -> int:
    """Mark matching user(s) opted out (or opted back in) from founder/optional emails."""
    query = db.query(User)
    if user_id:
        query = query.filter(User.id == user_id)
    elif email:
        normalized = _normalize_email_address(email)
        if not normalized:
            return 0
        query = query.filter(func.lower(User.email) == normalized)
    else:
        return 0

    users = query.all()
    if not users:
        return 0

    for user in users:
        user.email_opted_out = opted_out
        user.email_opt_out_reason = reason if opted_out else None
        db.add(user)
    db.commit()
    return len(users)


def verify_resend_webhook_signature(
    raw_body: bytes,
    headers: Mapping[str, str],
    secret: str,
    *,
    now_ts: int | None = None,
) -> bool:
    """Verify Resend/Svix HMAC-SHA256 webhook signature (svix-id, svix-timestamp, svix-signature)."""
    if not secret or not secret.strip():
        return False

    lower_headers = {k.lower(): v for k, v in headers.items()}
    svix_id = lower_headers.get("svix-id", "").strip()
    svix_timestamp = lower_headers.get("svix-timestamp", "").strip()
    svix_signature = lower_headers.get("svix-signature", "").strip()
    if not (svix_id and svix_timestamp and svix_signature):
        return False

    try:
        ts_int = int(svix_timestamp)
    except ValueError:
        return False

    current_ts = int(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
    if abs(current_ts - ts_int) > WEBHOOK_TOLERANCE_SECONDS:
        return False

    secret_part = secret.strip()
    if secret_part.startswith("whsec_"):
        secret_part = secret_part[len("whsec_") :]
    try:
        key_bytes = base64.b64decode(secret_part)
    except Exception:
        return False

    signed_content = f"{svix_id}.{svix_timestamp}.{raw_body.decode('utf-8', errors='strict')}".encode("utf-8")
    expected_sig = base64.b64encode(hmac.new(key_bytes, signed_content, hashlib.sha256).digest()).decode("ascii")

    for entry in svix_signature.split(" "):
        entry = entry.strip()
        if not entry:
            continue
        version, sep, provided_sig = entry.partition(",")
        if sep and version == "v1" and hmac.compare_digest(expected_sig, provided_sig):
            return True
    return False


def _extract_recipient_emails(data: dict[str, Any]) -> list[str]:
    raw_to = data.get("to")
    emails: list[str] = []
    if isinstance(raw_to, str):
        norm = _normalize_email_address(raw_to)
        if norm:
            emails.append(norm)
    elif isinstance(raw_to, list):
        for item in raw_to:
            if isinstance(item, str):
                norm = _normalize_email_address(item)
                if norm:
                    emails.append(norm)
    for field_name in ("email", "recipient"):
        val = data.get(field_name)
        if isinstance(val, str):
            norm = _normalize_email_address(val)
            if norm and norm not in emails:
                emails.append(norm)
    return emails


def process_resend_webhook_event(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    """Process Resend bounce, spam complaint, and optional 'stop' reply events."""
    event_type = str(payload.get("type") or "").strip().lower()
    data = payload.get("data")
    if not isinstance(data, dict):
        data = {}

    if event_type in {"email.bounced", "email.complained"}:
        reason = "resend_bounced" if event_type == "email.bounced" else "resend_complained"
        recipients = _extract_recipient_emails(data)
        updated = 0
        for addr in recipients:
            updated += set_user_email_opt_out(db, email=addr, opted_out=True, reason=reason)
        logger.info("resend_webhook_processed event=%s recipients=%d opted_out=%d", event_type, len(recipients), updated)
        return {"event": event_type, "action": reason, "updated": updated}

    if event_type == "email.received":
        text_content = f"{data.get('subject') or ''}\n{data.get('text') or ''}"
        sender = _normalize_email_address(str(data.get("from") or ""))
        if sender and _STOP_REPLY_RE.search(text_content):
            updated = set_user_email_opt_out(db, email=sender, opted_out=True, reason="user_stop")
            return {"event": event_type, "action": "user_stop", "updated": updated}

    return {"event": event_type or "unknown", "action": "ignored", "updated": 0}


async def continuous_founder_email_loop(ready_event: threading.Event | None = None) -> None:
    """Periodic background scheduler that runs the capped daily founder-email pass."""
    interval_hours = _env_int("FOUNDER_EMAIL_INTERVAL_HOURS", DEFAULT_INTERVAL_HOURS, minimum=1, maximum=24)
    interval_seconds = interval_hours * 3600

    # Wait for DB init/seed before first check without blocking startup
    if ready_event is not None:
        while not ready_event.is_set():
            await asyncio.sleep(2.0)

    # Brief settle delay after startup so cold requests are never contended
    await asyncio.sleep(30.0)

    while True:
        try:
            if is_founder_email_enabled():
                def _run_once():
                    db = SessionLocal()
                    try:
                        return run_founder_email_batch(db)
                    finally:
                        db.close()

                await asyncio.to_thread(_run_once)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("founder_email_loop_error error_class=%s", type(exc).__name__)
        await asyncio.sleep(interval_seconds)
