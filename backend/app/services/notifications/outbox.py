"""Unified notifications outbox, background retry worker, rate limits, deduplication, and preferences."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
import inspect
import json
import logging
import os
import threading
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.brand import get_support_email
from app.db.models import EmailOutbox, NotificationPreference, User, generate_uuid
from app.db.session import SessionLocal
from app.services import email as email_service

logger = logging.getLogger(__name__)


class EmailCategory(str, Enum):
    SECURITY = "security"
    TRANSACTIONAL = "transactional"
    PRODUCT = "product"
    FOUNDER = "founder"


VALID_EMAIL_CATEGORIES = {c.value for c in EmailCategory}

# Per-recipient hourly caps per category (prevents accidental storms; SOS uses priority=1 & bypasses throttle)
CATEGORY_HOURLY_LIMITS: dict[str, int] = {
    EmailCategory.SECURITY.value: 15,
    EmailCategory.TRANSACTIONAL.value: 20,
    EmailCategory.PRODUCT.value: 5,
    EmailCategory.FOUNDER.value: 2,
}

DEFAULT_PRIORITY_BY_CATEGORY: dict[str, int] = {
    EmailCategory.SECURITY.value: 10,
    EmailCategory.TRANSACTIONAL.value: 30,
    EmailCategory.PRODUCT.value: 60,
    EmailCategory.FOUNDER.value: 70,
}

# Wake event signaled whenever a new email is enqueued so the async worker wakes immediately
_worker_wake_lock = threading.Lock()
_worker_wake_event: asyncio.Event | None = None
_worker_loop: asyncio.AbstractEventLoop | None = None
# In-process mutex preventing BackgroundTasks and the continuous worker loop from racing on the same batch
_outbox_drain_lock = threading.Lock()
# Lease timeout after which a crashed worker's "processing" row can be safely reclaimed
PROCESSING_LEASE_SECONDS = 120


def _as_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc) if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def is_sandbox_mode() -> bool:
    raw = os.getenv("EMAIL_SANDBOX_MODE", "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def get_sandbox_redirect_address() -> str:
    return os.getenv("EMAIL_SANDBOX_REDIRECT_TO", "").strip()


def get_default_from_address() -> str:
    return (
        os.getenv("EMAIL_FROM", "").strip()
        or os.getenv("SMTP_FROM", "").strip()
        or email_service.DEFAULT_EMAIL_FROM
    )


def notify_outbox_worker() -> None:
    """Wake the async background outbox worker immediately after enqueueing."""
    with _worker_wake_lock:
        ev = _worker_wake_event
        loop = _worker_loop
    if ev is not None and loop is not None and not loop.is_closed():
        try:
            loop.call_soon_threadsafe(ev.set)
        except RuntimeError:
            pass


def get_or_create_notification_preferences(db: Session, user_id: str) -> NotificationPreference:
    pref = (
        db.query(NotificationPreference)
        .filter(NotificationPreference.user_id == user_id)
        .first()
    )
    if pref is None:
        pref = NotificationPreference(
            id=generate_uuid(),
            user_id=user_id,
            product_emails_enabled=True,
            browser_chat_notifications_enabled=True,
        )
        db.add(pref)
        db.flush()
    return pref


def get_user_preferences_payload(db: Session, user_id: str) -> dict[str, Any]:
    pref = get_or_create_notification_preferences(db, user_id)
    db.commit()
    return {
        "product_emails_enabled": bool(pref.product_emails_enabled),
        "browser_chat_notifications_enabled": bool(pref.browser_chat_notifications_enabled),
        "security_emails_enabled": True,
        "transactional_emails_enabled": True,
        "security_locked": True,
        "transactional_locked": True,
    }


def update_user_preferences(
    db: Session,
    user_id: str,
    *,
    product_emails_enabled: bool | None = None,
    browser_chat_notifications_enabled: bool | None = None,
) -> dict[str, Any]:
    """Update mutable user preferences (only product emails & browser chat alerts can be muted)."""
    pref = get_or_create_notification_preferences(db, user_id)
    if product_emails_enabled is not None:
        pref.product_emails_enabled = bool(product_emails_enabled)
    if browser_chat_notifications_enabled is not None:
        pref.browser_chat_notifications_enabled = bool(browser_chat_notifications_enabled)
    pref.updated_at = datetime.now(timezone.utc)
    db.add(pref)
    db.commit()
    db.refresh(pref)
    return {
        "product_emails_enabled": bool(pref.product_emails_enabled),
        "browser_chat_notifications_enabled": bool(pref.browser_chat_notifications_enabled),
        "security_emails_enabled": True,
        "transactional_emails_enabled": True,
        "security_locked": True,
        "transactional_locked": True,
    }


def _should_suppress_for_preferences(
    db: Session,
    *,
    category: str,
    user_id: str | None,
    to_address: str,
) -> str | None:
    """Return suppression reason if email should be suppressed; security & transactional are never muted by user prefs."""
    if category == EmailCategory.PRODUCT.value and user_id:
        pref = (
            db.query(NotificationPreference)
            .filter(NotificationPreference.user_id == user_id)
            .first()
        )
        if pref is not None and not pref.product_emails_enabled:
            return "product_emails_muted"

    if category in {EmailCategory.PRODUCT.value, EmailCategory.FOUNDER.value}:
        norm = to_address.strip().lower()
        user_row = (
            db.query(User)
            .filter(User.id == user_id)
            .first()
            if user_id
            else db.query(User).filter(func.lower(User.email) == norm).first()
        )
        if user_row is not None and user_row.email_opted_out:
            return f"user_opted_out:{user_row.email_opt_out_reason or 'opt_out'}"
    return None


def _exceeds_recipient_rate_limit(
    db: Session,
    *,
    to_address: str,
    category: str,
    now_utc: datetime,
    bypass_rate_limit: bool,
) -> bool:
    if bypass_rate_limit:
        return False
    limit = CATEGORY_HOURLY_LIMITS.get(category, 15)
    cutoff = now_utc - timedelta(hours=1)
    norm = to_address.strip().lower()
    rows = (
        db.query(EmailOutbox.created_at)
        .filter(
            func.lower(EmailOutbox.to_address) == norm,
            EmailOutbox.category == category,
            EmailOutbox.status.in_(("pending", "processing", "sent", "sandbox")),
        )
        .all()
    )
    recent = sum(1 for (ts,) in rows if ts is not None and _as_utc(ts) >= cutoff)
    return recent >= limit


def enqueue_email(
    db: Session,
    *,
    category: EmailCategory | str,
    to_address: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
    from_address: str | None = None,
    reply_to: str | None = None,
    language: str = "en",
    user_id: str | None = None,
    idempotency_key: str | None = None,
    priority: int | None = None,
    max_attempts: int = 5,
    metadata: dict[str, Any] | None = None,
    bypass_rate_limit: bool = False,
    background_tasks: BackgroundTasks | None = None,
    commit: bool = True,
) -> EmailOutbox:
    """Persist an email into email_outbox without performing network I/O inside the web request."""
    cat_value = category.value if isinstance(category, EmailCategory) else str(category).strip().lower()
    if cat_value not in VALID_EMAIL_CATEGORIES:
        raise ValueError(f"Unsupported email category: {cat_value}")

    recipient = (to_address or "").strip()
    if not recipient:
        raise ValueError("Recipient email address is required.")

    # 1. Deduplication by idempotency_key
    if idempotency_key:
        existing = (
            db.query(EmailOutbox)
            .filter(EmailOutbox.idempotency_key == idempotency_key)
            .first()
        )
        if existing is not None:
            return existing

    now_utc = datetime.now(timezone.utc)
    effective_from = (from_address or get_default_from_address()).strip()
    effective_reply_to = (reply_to if reply_to is not None else get_support_email()).strip() or None
    effective_priority = (
        priority if priority is not None else DEFAULT_PRIORITY_BY_CATEGORY.get(cat_value, 50)
    )

    suppression_reason = _should_suppress_for_preferences(
        db, category=cat_value, user_id=user_id, to_address=recipient
    )
    if suppression_reason is None and _exceeds_recipient_rate_limit(
        db,
        to_address=recipient,
        category=cat_value,
        now_utc=now_utc,
        bypass_rate_limit=bypass_rate_limit,
    ):
        suppression_reason = "rate_limited"

    row = EmailOutbox(
        id=generate_uuid(),
        idempotency_key=idempotency_key,
        category=cat_value,
        priority=effective_priority,
        to_address=recipient,
        from_address=effective_from,
        reply_to=effective_reply_to,
        subject=subject[:255],
        text_body=text_body,
        html_body=html_body,
        language=(language or "en")[:16],
        user_id=user_id,
        status="suppressed" if suppression_reason else "pending",
        attempts=0,
        max_attempts=max(1, min(max_attempts, 10)),
        next_attempt_at=now_utc,
        last_error=suppression_reason,
        provider="suppressed" if suppression_reason else None,
        metadata_json=json.dumps(metadata, separators=(",", ":")) if metadata else None,
        created_at=now_utc,
        sent_at=None,
    )
    db.add(row)
    if commit:
        db.commit()
        db.refresh(row)
    else:
        db.flush()

    if row.status == "pending":
        notify_outbox_worker()
        if background_tasks is not None:
            background_tasks.add_task(drain_outbox_once_safe)

    return row


@dataclass
class OutboxDrainResult:
    processed: int = 0
    sent: int = 0
    sandboxed: int = 0
    retried: int = 0
    suppressed: int = 0
    dead: int = 0
    sent_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "processed": self.processed,
            "sent": self.sent,
            "sandboxed": self.sandboxed,
            "retried": self.retried,
            "suppressed": self.suppressed,
            "dead": self.dead,
        }


def _call_transport_send(
    transport: email_service.EmailTransport,
    *,
    to_address: str,
    subject: str,
    body: str,
    html_body: str | None,
    reply_to: str | None,
    from_address: str | None,
    idempotency_key: str | None = None,
) -> email_service.EmailDelivery:
    """Invoke transport.send() compatibly with custom test stubs lacking optional kwargs."""
    send_fn = transport.send
    try:
        sig = inspect.signature(send_fn)
        params = sig.parameters
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        accepts_from = "from_address" in params or has_var_kw
        accepts_idem = "idempotency_key" in params or has_var_kw
    except (TypeError, ValueError):
        accepts_from = True
        accepts_idem = False

    kwargs: dict[str, Any] = {
        "html_body": html_body,
        "reply_to": reply_to,
    }
    if accepts_from:
        kwargs["from_address"] = from_address
    if accepts_idem and idempotency_key:
        kwargs["idempotency_key"] = idempotency_key

    delivery = send_fn(to_address, subject, body, **kwargs)

    if delivery is None:
        return email_service.EmailDelivery("sent", provider="custom")
    return delivery


def _backoff_seconds(attempt_number: int) -> int:
    # 30s, 60s, 120s, 240s, capped at 3600s
    return min(3600, 30 * (2 ** max(0, attempt_number - 1)))


def _reclaim_expired_processing_rows(db: Session, now_utc: datetime) -> int:
    """Recover outbox rows stuck in 'processing' if a worker crashed mid-delivery."""
    stale_rows = (
        db.query(EmailOutbox)
        .filter(EmailOutbox.status == "processing")
        .all()
    )
    reclaimed = 0
    for stale in stale_rows:
        if stale.next_attempt_at is not None and _as_utc(stale.next_attempt_at) <= now_utc:
            stale.status = "pending"
            db.add(stale)
            reclaimed += 1
    if reclaimed:
        db.commit()
    return reclaimed


def process_outbox_batch(
    db: Session,
    *,
    limit: int = 25,
    now: datetime | None = None,
    transport: email_service.EmailTransport | None = None,
) -> OutboxDrainResult:
    """Drain due outbox items with atomic row claims, sandbox support, retries, and exponential backoff."""
    now_utc = _as_utc(now or datetime.now(timezone.utc))
    sandbox = is_sandbox_mode()
    sandbox_redirect = get_sandbox_redirect_address()

    _reclaim_expired_processing_rows(db, now_utc)

    pending_rows = (
        db.query(EmailOutbox)
        .filter(EmailOutbox.status == "pending")
        .order_by(EmailOutbox.priority.asc(), EmailOutbox.created_at.asc())
        .limit(max(1, min(limit, 200)) * 2)
        .all()
    )
    due_rows = [r for r in pending_rows if _as_utc(r.next_attempt_at) <= now_utc][:limit]

    result = OutboxDrainResult()
    if not due_rows:
        return result

    effective_transport = transport if transport is not None else email_service.get_email_transport()

    for row in due_rows:
        # Atomically claim this row (status: pending -> processing) so concurrent workers,
        # BackgroundTasks, or multi-instance deploys can never deliver the same email twice.
        claimed = (
            db.query(EmailOutbox)
            .filter(EmailOutbox.id == row.id, EmailOutbox.status == "pending")
            .update(
                {
                    EmailOutbox.status: "processing",
                    EmailOutbox.next_attempt_at: now_utc + timedelta(seconds=PROCESSING_LEASE_SECONDS),
                },
                synchronize_session=False,
            )
        )
        db.commit()
        if claimed != 1:
            continue
        db.refresh(row)

        result.processed += 1

        # Re-check mute preference right before delivery in case user muted product emails while queued
        suppressed_reason = _should_suppress_for_preferences(
            db, category=row.category, user_id=row.user_id, to_address=row.to_address
        )
        if suppressed_reason:
            row.status = "suppressed"
            row.last_error = suppressed_reason
            row.provider = "suppressed"
            db.add(row)
            db.commit()
            result.suppressed += 1
            continue

        # Pure sandbox capture (no outbound SMTP/Resend traffic)
        if sandbox and not sandbox_redirect:
            row.attempts += 1
            row.status = "sandbox"
            row.provider = "sandbox"
            row.sent_at = now_utc
            row.last_error = None
            db.add(row)
            db.commit()
            result.sandboxed += 1
            result.sent_ids.append(row.id)
            continue

        target_to = sandbox_redirect if (sandbox and sandbox_redirect) else row.to_address
        target_subject = (
            f"[SANDBOX -> {row.to_address}] {row.subject}"[:255]
            if (sandbox and sandbox_redirect)
            else row.subject
        )

        row.attempts += 1
        try:
            delivery = _call_transport_send(
                effective_transport,
                to_address=target_to,
                subject=target_subject,
                body=row.text_body,
                html_body=row.html_body,
                reply_to=row.reply_to,
                from_address=row.from_address,
                idempotency_key=f"matsya-outbox-{row.id}",
            )
        except Exception as exc:
            delivery = email_service.EmailDelivery(
                "failed",
                reason=type(exc).__name__,
                provider="exception",
            )

        row.provider = delivery.provider
        if delivery.status == "sent":
            row.status = "sandbox" if (sandbox and sandbox_redirect) else "sent"
            row.sent_at = now_utc
            row.last_error = None
            db.add(row)
            db.commit()
            if row.status == "sandbox":
                result.sandboxed += 1
            else:
                result.sent += 1
            result.sent_ids.append(row.id)
        elif delivery.status == "not_sent":
            row.status = "suppressed"
            row.last_error = delivery.reason or "email_gateway_unconfigured"
            db.add(row)
            db.commit()
            result.suppressed += 1
        else:
            row.last_error = delivery.reason or "delivery_failed"
            if row.attempts >= row.max_attempts:
                row.status = "dead"
                result.dead += 1
            else:
                row.status = "pending"
                row.next_attempt_at = now_utc + timedelta(seconds=_backoff_seconds(row.attempts))
                result.retried += 1
            db.add(row)
            db.commit()

    return result


def drain_outbox_once_safe(limit: int = 25) -> OutboxDrainResult:
    """Safe serialized wrapper for FastAPI BackgroundTasks and thread executors."""
    with _outbox_drain_lock:
        db = SessionLocal()
        try:
            return process_outbox_batch(db, limit=limit)
        except Exception as exc:
            logger.warning("outbox_drain_error error_class=%s", type(exc).__name__)
            return OutboxDrainResult()
        finally:
            db.close()


async def continuous_outbox_worker_loop(ready_event: threading.Event | None = None) -> None:
    """Continuous async background worker draining email_outbox with wake notifications."""
    global _worker_wake_event, _worker_loop
    try:
        poll_seconds = max(1.0, min(float(os.getenv("OUTBOX_POLL_SECONDS", "5.0") or "5.0"), 60.0))
    except ValueError:
        poll_seconds = 5.0

    if ready_event is not None:
        while not ready_event.is_set():
            await asyncio.sleep(1.0)

    wake = asyncio.Event()
    loop = asyncio.get_running_loop()
    with _worker_wake_lock:
        _worker_wake_event = wake
        _worker_loop = loop

    try:
        while True:
            try:
                await asyncio.to_thread(drain_outbox_once_safe, 25)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("outbox_worker_loop_error error_class=%s", type(exc).__name__)

            wake.clear()
            try:
                await asyncio.wait_for(wake.wait(), timeout=poll_seconds)
            except asyncio.TimeoutError:
                pass
    finally:
        with _worker_wake_lock:
            if _worker_wake_event is wake:
                _worker_wake_event = None
                _worker_loop = None
