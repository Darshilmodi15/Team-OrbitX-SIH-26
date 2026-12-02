"""Admin operational alert emails (H3) sent from alerts@matsya.app via the durable outbox."""
from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta, timezone
import logging
import os
import re
import threading
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy.orm import Session

from app.db.models import DeviceSession, User
from app.services.notifications.outbox import EmailCategory, enqueue_email
from app.services.notifications.user_emails import format_ist_time, parse_user_agent

logger = logging.getLogger(__name__)

DEFAULT_ADMIN_ALERT_FROM = "Matsya Alerts <alerts@matsya.app>"
VALID_LOGIN_ALERT_MODES = {"all", "first_login_only", "daily_digest"}

_SENSITIVE_PATTERNS = (
    re.compile(r"(?i)(password|passwd|pwd|otp|verification\s+code|secret|bearer)\s*[:=]\s*\S+"),
    re.compile(r"\bBearer\s+[A-Za-z0-9\-_\.=]+\b"),
)

_error_lock = threading.Lock()
_error_timestamps: deque[float] = deque(maxlen=500)


def get_admin_notify_email() -> str:
    return os.getenv("ADMIN_NOTIFY_EMAIL", "").strip()


def get_admin_alert_from() -> str:
    return os.getenv("ADMIN_ALERT_FROM", "").strip() or DEFAULT_ADMIN_ALERT_FROM


def get_admin_login_alerts_mode() -> str:
    raw = os.getenv("ADMIN_LOGIN_ALERTS", "all").strip().lower()
    return raw if raw in VALID_LOGIN_ALERT_MODES else "all"


def _scrub(text: str | None) -> str:
    if not text:
        return ""
    cleaned = str(text)
    for pat in _SENSITIVE_PATTERNS:
        cleaned = pat.sub("[REDACTED]", cleaned)
    return cleaned


def _enqueue_admin_email(
    db: Session,
    *,
    subject: str,
    lines: list[str],
    priority: int,
    event_name: str,
    idempotency_key: str | None = None,
    bypass_rate_limit: bool = False,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    admin_to = get_admin_notify_email()
    if not admin_to:
        return None
    safe_body = "\n".join(_scrub(line) for line in lines) + "\n"
    return enqueue_email(
        db,
        category=EmailCategory.SECURITY,
        to_address=admin_to,
        from_address=get_admin_alert_from(),
        reply_to=None,
        subject=_scrub(subject),
        text_body=safe_body,
        html_body=None,
        language="en",
        idempotency_key=idempotency_key,
        priority=priority,
        bypass_rate_limit=bypass_rate_limit,
        metadata={"event": event_name},
        background_tasks=background_tasks,
        commit=commit,
    )


def enqueue_admin_new_signup(
    db: Session,
    *,
    user_id: str,
    name: str,
    email: str | None,
    mobile_number: str | None = None,
    language: str = "en",
    method: str = "email_otp",
    created_at: datetime | None = None,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    time_ist = format_ist_time(created_at)
    return _enqueue_admin_email(
        db,
        subject=f"[Matsya Signup] {name} ({email or mobile_number or user_id})",
        lines=[
            "New Matsya user signup",
            "",
            f"Name: {name}",
            f"Email: {email or 'None'}",
            f"Mobile: {mobile_number or 'None'} (not verified)",
            f"Method: {method}",
            f"Language: {language}",
            f"Time (IST): {time_ist}",
            f"User ID: {user_id}",
        ],
        priority=20,
        event_name="admin_new_signup",
        idempotency_key=f"admin-signup:{user_id}",
        background_tasks=background_tasks,
        commit=commit,
    )


def enqueue_admin_user_login(
    db: Session,
    *,
    user_id: str,
    name: str,
    email: str | None,
    user_agent: str = "",
    approx_location: str = "Unknown city",
    is_first_login: bool = False,
    signed_in_at: datetime | None = None,
    session_id: str | None = None,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    mode = get_admin_login_alerts_mode()
    if mode == "daily_digest":
        return None
    if mode == "first_login_only" and not is_first_login:
        return None

    _, _, device_name = parse_user_agent(user_agent)
    time_ist = format_ist_time(signed_in_at)
    idem_key = (
        f"admin-first-login:{user_id}"
        if mode == "first_login_only"
        else (f"admin-login:{session_id}" if session_id else None)
    )
    return _enqueue_admin_email(
        db,
        subject=f"[Matsya Login] {name} — {device_name}",
        lines=[
            "Matsya user login",
            "",
            f"Name: {name}",
            f"Email: {email or 'None'}",
            f"Time (IST): {time_ist}",
            f"Device: {device_name}",
            f"Approximate place: {approx_location or 'Unknown city'}",
            f"Alert mode: {mode}",
        ],
        priority=25,
        event_name="admin_user_login",
        idempotency_key=idem_key,
        background_tasks=background_tasks,
        commit=commit,
    )


def enqueue_admin_daily_login_digest(
    db: Session,
    *,
    now: datetime | None = None,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    """Send a daily digest of user logins when ADMIN_LOGIN_ALERTS=daily_digest."""
    if get_admin_login_alerts_mode() != "daily_digest":
        return None
    now_utc = now or datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    since = now_utc - timedelta(hours=24)
    rows = (
        db.query(DeviceSession, User)
        .join(User, User.id == DeviceSession.user_id)
        .filter(DeviceSession.created_at >= since)
        .order_by(DeviceSession.created_at.desc())
        .limit(100)
        .all()
    )
    if not rows:
        return None
    day_key = now_utc.strftime("%Y-%m-%d")
    lines = [
        f"Matsya Daily Login Digest ({format_ist_time(now_utc)})",
        f"Total logins in last 24h: {len(rows)}",
        "",
    ]
    for sess, user in rows:
        lines.append(
            f"- {user.name} ({user.email or user.id}) | {format_ist_time(sess.created_at)} | "
            f"{sess.device_name or 'Web Browser'} | {sess.approx_location or 'Unknown city'}"
        )
    return _enqueue_admin_email(
        db,
        subject=f"[Matsya Daily Login Digest] {len(rows)} login(s) — {day_key}",
        lines=lines,
        priority=40,
        event_name="admin_login_daily_digest",
        idempotency_key=f"admin-login-digest:{day_key}",
        background_tasks=background_tasks,
        commit=commit,
    )


def enqueue_admin_portal_login(
    db: Session,
    *,
    user_id: str,
    name: str,
    email: str | None,
    role: str,
    user_agent: str = "",
    approx_location: str = "Unknown city",
    ip_address: str = "",
    signed_in_at: datetime | None = None,
    session_id: str | None = None,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    """Always alert ADMIN_NOTIFY_EMAIL on every Admin or Officer portal login."""
    _, _, device_name = parse_user_agent(user_agent)
    time_ist = format_ist_time(signed_in_at)
    return _enqueue_admin_email(
        db,
        subject=f"[Matsya Portal Login] {role}: {name} ({email or user_id})",
        lines=[
            "Privileged Matsya portal login",
            "",
            f"Role: {role}",
            f"Name: {name}",
            f"Email: {email or 'None'}",
            f"Time (IST): {time_ist}",
            f"Device: {device_name}",
            f"Approximate place: {approx_location or 'Unknown city'}",
            f"IP: {ip_address or 'Unknown'}",
        ],
        priority=5,
        event_name="admin_portal_login",
        idempotency_key=f"admin-portal-login:{session_id}" if session_id else None,
        bypass_rate_limit=True,
        background_tasks=background_tasks,
        commit=commit,
    )


def enqueue_admin_sos_alert(
    db: Session,
    *,
    sos_id: str,
    reporter_name: str,
    reporter_email: str | None,
    contact_phone: str | None,
    phone_verified: bool,
    lat: float,
    lon: float,
    accuracy_m: float | None,
    vessel_name: str,
    crew_count: int,
    emergency_nature: str,
    assigned_mrcc: str,
    notes: str | None = None,
    recorded_at: datetime | None = None,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    """Instant, highest-priority SOS alert to ADMIN_NOTIFY_EMAIL (never rate-limited)."""
    time_ist = format_ist_time(recorded_at)
    maps_url = f"https://www.google.com/maps?q={lat:.6f},{lon:.6f}"
    acc = f"±{round(accuracy_m)} m" if accuracy_m is not None else "Not reported"
    phone_str = (
        f"{contact_phone} ({'Verified' if phone_verified else 'Not verified'})"
        if contact_phone
        else "None"
    )
    return _enqueue_admin_email(
        db,
        subject=f"[URGENT SOS] {sos_id} — {emergency_nature} ({assigned_mrcc})",
        lines=[
            "URGENT: Maritime SOS Recorded on Matsya",
            "",
            f"SOS ID: {sos_id}",
            f"Time (IST): {time_ist}",
            f"Coordinates: {lat:.6f}, {lon:.6f} ({acc})",
            f"Google Maps: {maps_url}",
            f"Assigned MRCC: {assigned_mrcc}",
            f"Reporter: {reporter_name} ({reporter_email or 'No email'})",
            f"Contact phone: {phone_str}",
            f"Vessel: {vessel_name} (Crew: {crew_count})",
            f"Nature: {emergency_nature}",
            f"Notes: {notes or 'None'}",
        ],
        priority=1,
        event_name="admin_sos_alert",
        idempotency_key=f"admin-sos:{sos_id}",
        bypass_rate_limit=True,
        background_tasks=background_tasks,
        commit=commit,
    )


def enqueue_admin_feedback_alert(
    db: Session,
    *,
    feedback_id: str,
    rating: int,
    message: str,
    contact: str | None,
    user_id: str | None,
    user_name: str | None,
    user_email: str | None,
    page_path: str | None,
    language: str | None,
    created_at: datetime | None = None,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    time_ist = format_ist_time(created_at)
    return _enqueue_admin_email(
        db,
        subject=f"[Matsya Feedback] {rating}/5 from {user_name or contact or 'Visitor'}",
        lines=[
            "Full user feedback submitted on Matsya",
            "",
            f"Feedback ID: {feedback_id}",
            f"Rating: {rating}/5",
            f"User: {user_name or 'Anonymous'} ({user_email or 'No account email'} | ID: {user_id or 'anon'})",
            f"Contact provided: {contact or 'None'}",
            f"Page: {page_path or 'Unknown'} | Language: {language or 'en'}",
            f"Time (IST): {time_ist}",
            "",
            "Message:",
            message,
        ],
        priority=20,
        event_name="admin_feedback",
        idempotency_key=f"admin-feedback:{feedback_id}",
        background_tasks=background_tasks,
        commit=commit,
    )


def enqueue_admin_chat_misuse_alert(
    db: Session,
    *,
    log_id: str,
    user_id: str,
    user_name: str,
    user_email: str | None,
    reason: str,
    excerpt: str,
    flags_24h: int,
    flagged_at: datetime | None = None,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
):
    time_ist = format_ist_time(flagged_at)
    return _enqueue_admin_email(
        db,
        subject=f"[Matsya Chat Misuse] {reason} — {flags_24h} flag(s) in 24h",
        lines=[
            "Flagged chat message for admin review",
            "",
            f"Log ID: {log_id}",
            f"User: {user_name} ({user_email or 'No email'} | ID: {user_id})",
            f"Reason: {reason}",
            f"Flags in last 24h: {flags_24h}",
            f"Time (IST): {time_ist}",
            "",
            "Excerpt:",
            excerpt[:400],
        ],
        priority=15,
        event_name="admin_chat_misuse",
        idempotency_key=f"admin-misuse:{log_id}",
        background_tasks=background_tasks,
        commit=commit,
    )


def reset_error_spike_tracker() -> None:
    """Clear in-memory error spike window (used in unit tests)."""
    with _error_lock:
        _error_timestamps.clear()


def record_server_error_and_check_spike(
    db: Session,
    *,
    path: str,
    error_class: str,
    now: datetime | None = None,
    background_tasks: BackgroundTasks | None = None,
) -> bool:
    """Track 5xx error occurrences and enqueue an admin spike alert when threshold is crossed."""
    now_utc = now or datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    now_ts = now_utc.timestamp()

    window_sec = int(os.getenv("ADMIN_ERROR_SPIKE_WINDOW_SEC", "300") or "300")
    threshold = int(os.getenv("ADMIN_ERROR_SPIKE_THRESHOLD", "5") or "5")

    with _error_lock:
        _error_timestamps.append(now_ts)
        cutoff = now_ts - window_sec
        while _error_timestamps and _error_timestamps[0] < cutoff:
            _error_timestamps.popleft()
        recent_count = len(_error_timestamps)

    if recent_count < threshold:
        return False

    bucket = int(now_ts // 900)  # At most 1 error-spike alert per 15 minutes
    row = _enqueue_admin_email(
        db,
        subject=f"[Matsya Error Spike] {recent_count} server errors in {window_sec // 60} min",
        lines=[
            "Elevated server error rate detected on Matsya API",
            "",
            f"Errors in last {window_sec}s: {recent_count} (threshold: {threshold})",
            f"Latest route: {path}",
            f"Latest exception type: {error_class}",
            f"Time (IST): {format_ist_time(now_utc)}",
        ],
        priority=5,
        event_name="admin_error_spike",
        idempotency_key=f"admin-error-spike:{bucket}",
        bypass_rate_limit=True,
        background_tasks=background_tasks,
    )
    return row is not None
