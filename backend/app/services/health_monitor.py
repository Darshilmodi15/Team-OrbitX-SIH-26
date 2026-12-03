"""Deep health checks (API, database/Neon, email provider) and 5-minute synthetic login monitor (I1)."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import logging
import os
import socket
import threading
import time
from typing import Any, Optional

import httpx
from sqlalchemy import text

from app.core.brand import APP_NAME
from app.db.session import DATABASE_URL, SessionLocal, engine
from app.services.email import ResendEmailTransport, SMTPEmailTransport, get_email_transport, is_email_configured

logger = logging.getLogger(__name__)

RESEND_DOMAINS_URL = "https://api.resend.com/domains"
EMAIL_PROBE_CACHE_TTL_SECONDS = 60.0
SYNTHETIC_DEFAULT_INTERVAL_SECONDS = 300  # 5 minutes
SYNTHETIC_ALERT_COOLDOWN_SECONDS = 900    # 15 minutes between repeat failure emails

_STARTED_AT = time.monotonic()
_email_probe_lock = threading.Lock()
_email_probe_cache: dict[str, Any] = {"checked_at": 0.0, "result": None}

_synthetic_lock = threading.Lock()
_synthetic_state: dict[str, Any] = {
    "last_status": "never_run",
    "last_checked_at": None,
    "last_latency_ms": None,
    "last_error": None,
    "consecutive_failures": 0,
    "last_alert_sent_at": None,
}


def reset_health_monitor_state() -> None:
    """Reset in-memory probe caches and synthetic state (used in tests)."""
    with _email_probe_lock:
        _email_probe_cache["checked_at"] = 0.0
        _email_probe_cache["result"] = None
    with _synthetic_lock:
        _synthetic_state.update(
            {
                "last_status": "never_run",
                "last_checked_at": None,
                "last_latency_ms": None,
                "last_error": None,
                "consecutive_failures": 0,
                "last_alert_sent_at": None,
            }
        )


def _is_production() -> bool:
    return (os.getenv("APP_ENV") or os.getenv("ENVIRONMENT") or "").strip().lower() in {
        "production",
        "prod",
    }


def is_neon_pooled_url(url: str) -> Optional[bool]:
    """Return True if a Neon PostgreSQL URL uses the PgBouncer pooler endpoint, False if direct Neon, None otherwise."""
    lowered = (url or "").lower()
    if "neon.tech" not in lowered:
        return None
    return "-pooler." in lowered or "pooler." in lowered


def is_synthetic_monitor_email(email: Optional[str]) -> bool:
    """Return True when an email matches the configured synthetic login test account."""
    target = os.getenv("SYNTHETIC_LOGIN_EMAIL", "").strip().lower()
    if not target or not email:
        return False
    return email.strip().lower() == target


def check_database_health() -> dict[str, Any]:
    """Run a fast SELECT 1 connectivity & latency check against the active database (Neon/SQLite)."""
    started = time.perf_counter()
    dialect = engine.dialect.name
    pooled = is_neon_pooled_url(DATABASE_URL)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        result: dict[str, Any] = {
            "status": "ok",
            "dialect": dialect,
            "latency_ms": latency_ms,
        }
        if pooled is not None:
            result["pooled"] = pooled
        return result
    except Exception as exc:
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        logger.warning("health_database_failed error_class=%s", type(exc).__name__)
        result = {
            "status": "error",
            "dialect": dialect,
            "latency_ms": latency_ms,
            "error_class": type(exc).__name__,
        }
        if pooled is not None:
            result["pooled"] = pooled
        return result


def _probe_email_provider_live() -> dict[str, Any]:
    """Perform a non-sending read-only reachability check against the active email transport."""
    transport = get_email_transport()
    started = time.perf_counter()

    if isinstance(transport, ResendEmailTransport):
        try:
            with httpx.Client(timeout=4.0, verify=True) as client:
                resp = client.get(
                    RESEND_DOMAINS_URL,
                    headers={"Authorization": f"Bearer {transport.api_key}"},
                )
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            # Resend may return 200 (full-access key) or 401/403 (restricted send-only key or invalid key).
            # A 401 with "restricted_api_key" proves key + Resend API are reachable!
            if 200 <= resp.status_code < 300:
                return {
                    "status": "ok",
                    "provider": "resend",
                    "configured": True,
                    "live_checked": True,
                    "latency_ms": latency_ms,
                    "http_status": resp.status_code,
                }
            body_lower = (resp.text or "").lower()
            if resp.status_code in (401, 403) and "restricted" in body_lower:
                return {
                    "status": "ok",
                    "provider": "resend",
                    "configured": True,
                    "live_checked": True,
                    "latency_ms": latency_ms,
                    "http_status": resp.status_code,
                    "note": "send_only_key_reachable",
                }
            return {
                "status": "error",
                "provider": "resend",
                "configured": True,
                "live_checked": True,
                "latency_ms": latency_ms,
                "http_status": resp.status_code,
                "error_class": f"HTTP_{resp.status_code}",
            }
        except Exception as exc:
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            return {
                "status": "error",
                "provider": "resend",
                "configured": True,
                "live_checked": True,
                "latency_ms": latency_ms,
                "error_class": type(exc).__name__,
            }

    if isinstance(transport, SMTPEmailTransport):
        try:
            with socket.create_connection((transport.host, transport.port), timeout=4.0):
                pass
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            return {
                "status": "ok",
                "provider": "smtp",
                "configured": True,
                "live_checked": True,
                "latency_ms": latency_ms,
            }
        except Exception as exc:
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            return {
                "status": "error",
                "provider": "smtp",
                "configured": True,
                "live_checked": True,
                "latency_ms": latency_ms,
                "error_class": type(exc).__name__,
            }

    return {
        "status": "unconfigured",
        "provider": "none",
        "configured": False,
        "live_checked": False,
    }


def check_email_provider_health(*, live: Optional[bool] = None, bypass_cache: bool = False) -> dict[str, Any]:
    """Check email provider configuration and (when enabled) cached live reachability."""
    configured = is_email_configured()
    provider_env = os.getenv("EMAIL_PROVIDER", "smtp").strip().lower() or "smtp"
    if not configured:
        return {
            "status": "error" if _is_production() else "unconfigured",
            "provider": "none",
            "configured": False,
            "live_checked": False,
        }

    if live is None:
        raw_live = os.getenv("HEALTH_CHECK_EMAIL_LIVE", "").strip().lower()
        if raw_live in {"1", "true", "yes"}:
            live = True
        elif raw_live in {"0", "false", "no"}:
            live = False
        else:
            # Default to live probe in production only so offline test suites remain hermetic
            live = _is_production()

    if not live:
        transport = get_email_transport()
        provider_name = (
            "resend"
            if isinstance(transport, ResendEmailTransport)
            else "smtp"
            if isinstance(transport, SMTPEmailTransport)
            else provider_env
        )
        return {
            "status": "ok",
            "provider": provider_name,
            "configured": True,
            "live_checked": False,
        }

    now = time.monotonic()
    with _email_probe_lock:
        if (
            not bypass_cache
            and _email_probe_cache["result"] is not None
            and (now - _email_probe_cache["checked_at"]) < EMAIL_PROBE_CACHE_TTL_SECONDS
        ):
            return dict(_email_probe_cache["result"])

    result = _probe_email_provider_live()
    with _email_probe_lock:
        _email_probe_cache["checked_at"] = now
        _email_probe_cache["result"] = dict(result)
    return result


def get_synthetic_status_snapshot() -> dict[str, Any]:
    configured = bool(
        os.getenv("SYNTHETIC_LOGIN_EMAIL", "").strip()
        and os.getenv("SYNTHETIC_LOGIN_PASSWORD", "").strip()
    )
    with _synthetic_lock:
        return {
            "configured": configured,
            "last_status": _synthetic_state["last_status"],
            "last_checked_at": _synthetic_state["last_checked_at"],
            "last_latency_ms": _synthetic_state["last_latency_ms"],
            "consecutive_failures": _synthetic_state["consecutive_failures"],
        }


def build_health_report(
    *,
    strict_email: bool = False,
    live_email: Optional[bool] = None,
    bypass_cache: bool = False,
) -> tuple[int, dict[str, Any]]:
    """Evaluate API, database (Neon), and email provider health and return (HTTP status, body)."""
    db_check = check_database_health()
    email_check = check_email_provider_health(live=live_email, bypass_cache=bypass_cache)

    db_ok = db_check["status"] == "ok"
    require_email = strict_email or _is_production() or (
        os.getenv("HEALTH_STRICT_EMAIL", "false").strip().lower() in {"1", "true", "yes"}
    )
    email_ok = email_check["status"] == "ok" or (
        not require_email and email_check["status"] == "unconfigured"
    )

    if db_ok and email_ok:
        overall = "healthy"
        http_code = 200
    elif not db_ok:
        overall = "unhealthy"
        http_code = 503
    else:
        overall = "degraded"
        http_code = 503

    payload = {
        "status": overall,
        "login_available": db_ok,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "uptime_seconds": round(time.monotonic() - _STARTED_AT, 1),
        "checks": {
            "api": {"status": "ok"},
            "database": db_check,
            "email": email_check,
        },
        "synthetic_login": get_synthetic_status_snapshot(),
    }
    return http_code, payload


def _send_monitor_alert_email(subject: str, body: str) -> str:
    """Send an operational monitor alert to ADMIN_NOTIFY_EMAIL (direct transport fallback if DB is down)."""
    recipient = os.getenv("ADMIN_NOTIFY_EMAIL", "").strip()
    if not recipient:
        return "skipped_no_recipient"

    from_addr = (
        os.getenv("ADMIN_ALERT_FROM", "").strip()
        or f"{APP_NAME} Alerts <alerts@matsya.app>"
    )
    # Try durable outbox first if DB is healthy, otherwise fall back directly to Resend/SMTP transport
    try:
        from app.services.notifications.outbox import EmailCategory, drain_outbox_once_safe, enqueue_email

        db = SessionLocal()
        try:
            enqueue_email(
                db,
                category=EmailCategory.SECURITY,
                to_address=recipient,
                from_address=from_addr,
                subject=subject,
                text_body=body,
                priority=1,
                bypass_rate_limit=True,
                commit=True,
            )
        finally:
            db.close()
        drain_outbox_once_safe(limit=5)
        return "sent_via_outbox"
    except Exception:
        pass

    try:
        transport = get_email_transport()
        delivery = transport.send(
            recipient,
            subject,
            body,
            html_body=None,
            from_address=from_addr,
        )
        return delivery.status
    except Exception as exc:
        logger.warning("synthetic_alert_email_failed error_class=%s", type(exc).__name__)
        return "failed"


def _record_synthetic_outcome(
    *,
    ok: bool,
    latency_ms: float,
    reason: Optional[str] = None,
    notify_on_failure: bool = True,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    should_send_failure = False
    should_send_recovery = False
    prev_failures = 0

    with _synthetic_lock:
        prev_failures = int(_synthetic_state["consecutive_failures"])
        _synthetic_state["last_checked_at"] = now_iso
        _synthetic_state["last_latency_ms"] = round(latency_ms, 2)
        if ok:
            _synthetic_state["last_status"] = "ok"
            _synthetic_state["last_error"] = None
            _synthetic_state["consecutive_failures"] = 0
            if prev_failures > 0:
                should_send_recovery = True
        else:
            _synthetic_state["last_status"] = "failed"
            _synthetic_state["last_error"] = reason or "UNKNOWN_FAILURE"
            _synthetic_state["consecutive_failures"] = prev_failures + 1
            last_alert: Optional[datetime] = _synthetic_state["last_alert_sent_at"]
            if notify_on_failure and (
                last_alert is None
                or (now - last_alert) >= timedelta(seconds=SYNTHETIC_ALERT_COOLDOWN_SECONDS)
            ):
                _synthetic_state["last_alert_sent_at"] = now
                should_send_failure = True

        consecutive = _synthetic_state["consecutive_failures"]

    alert_status = "not_needed"
    if should_send_failure:
        alert_status = _send_monitor_alert_email(
            subject=f"[{APP_NAME} ALERT] Synthetic login check FAILED",
            body=(
                f"{APP_NAME} 5-minute synthetic login check failed.\n\n"
                f"Time (UTC): {now_iso}\n"
                f"Reason: {reason or 'UNKNOWN_FAILURE'}\n"
                f"Consecutive failures: {consecutive}\n"
                f"Latency: {round(latency_ms, 2)} ms\n\n"
                f"Immediate action: inspect https://api.matsya.app/health, Render logs, "
                f"Neon database status, and Resend delivery status."
            ),
        )
    elif should_send_recovery:
        alert_status = _send_monitor_alert_email(
            subject=f"[{APP_NAME} RECOVERED] Synthetic login check passing again",
            body=(
                f"{APP_NAME} synthetic login check has recovered.\n\n"
                f"Time (UTC): {now_iso}\n"
                f"Prior consecutive failures: {prev_failures}\n"
                f"Current latency: {round(latency_ms, 2)} ms\n"
            ),
        )

    return {
        "ok": ok,
        "status": "ok" if ok else "failed",
        "reason": reason,
        "latency_ms": round(latency_ms, 2),
        "checked_at": now_iso,
        "consecutive_failures": consecutive,
        "alert_status": alert_status,
    }


def _classify_synthetic_login_failure(exc: Exception) -> str:
    """Map auth/login exceptions to static safe diagnostic codes without exposing raw exception text."""
    exc_name = type(exc).__name__
    if exc_name == "EmailVerificationRequiredError":
        return "LOGIN_FAILED:EMAIL_VERIFICATION_REQUIRED"
    if isinstance(exc, ValueError):
        msg_lower = str(exc).lower()
        if "invalid email" in msg_lower or "invalid phone" in msg_lower or "password" in msg_lower:
            return "LOGIN_FAILED:Invalid email/phone or password."
        if "not found" in msg_lower or "account" in msg_lower:
            return "LOGIN_FAILED:ACCOUNT_NOT_FOUND"
        if "locked" in msg_lower or "too many" in msg_lower:
            return "LOGIN_FAILED:ACCOUNT_RATE_LIMITED"
        return "LOGIN_FAILED:VALIDATION_ERROR"
    status_code = getattr(exc, "status_code", None)
    if status_code == 401:
        return "LOGIN_FAILED:UNAUTHORIZED"
    if status_code == 403:
        return "LOGIN_FAILED:FORBIDDEN"
    if status_code == 429:
        return "LOGIN_FAILED:RATE_LIMITED"
    return "LOGIN_FAILED:INTERNAL_ERROR"


def run_synthetic_login_check_inprocess(
    *,
    email: Optional[str] = None,
    password: Optional[str] = None,
    notify_on_failure: bool = True,
) -> dict[str, Any]:
    """Run an end-to-end DB + Auth login + session cleanup check in-process (never logs passwords)."""
    target_email = (email if email is not None else os.getenv("SYNTHETIC_LOGIN_EMAIL", "")).strip()
    target_password = password if password is not None else os.getenv("SYNTHETIC_LOGIN_PASSWORD", "")

    if not target_email or not target_password:
        return {
            "ok": False,
            "status": "unconfigured",
            "reason": "SYNTHETIC_CREDENTIALS_NOT_SET",
            "latency_ms": 0.0,
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "consecutive_failures": 0,
            "alert_status": "not_needed",
        }

    started = time.perf_counter()
    try:
        # 1. Verify database connectivity
        db_health = check_database_health()
        if db_health["status"] != "ok":
            return _record_synthetic_outcome(
                ok=False,
                latency_ms=(time.perf_counter() - started) * 1000.0,
                reason="DB_CHECK_FAILED",
                notify_on_failure=notify_on_failure,
            )

        # 2. Verify real login + JWT issuance + session persistence
        from app.services.auth.auth_service import auth_service, decode_token

        profile, access_token = auth_service.login(
            target_email,
            target_password,
            user_agent="Matsya-SyntheticMonitor/1.0",
            ip_address="127.0.0.1",
            approx_location="Synthetic Monitor",
        )
        if not access_token or not profile:
            return _record_synthetic_outcome(
                ok=False,
                latency_ms=(time.perf_counter() - started) * 1000.0,
                reason="EMPTY_LOGIN_TOKEN",
                notify_on_failure=notify_on_failure,
            )

        # 3. Verify JWT validates cleanly and clean up synthetic session row
        payload = decode_token(access_token)
        if not payload or payload.get("sub") != profile.id:
            return _record_synthetic_outcome(
                ok=False,
                latency_ms=(time.perf_counter() - started) * 1000.0,
                reason="INVALID_TOKEN_ISSUED",
                notify_on_failure=notify_on_failure,
            )

        jti = payload.get("jti")
        if jti:
            from app.db.models import DeviceSession

            db = SessionLocal()
            try:
                db.query(DeviceSession).filter(DeviceSession.id == jti).delete(synchronize_session=False)
                db.commit()
            finally:
                db.close()

        return _record_synthetic_outcome(
            ok=True,
            latency_ms=(time.perf_counter() - started) * 1000.0,
            reason=None,
            notify_on_failure=notify_on_failure,
        )
    except Exception as exc:
        reason = _classify_synthetic_login_failure(exc)
        logger.warning(
            "synthetic_login_check_failed error_type=%s reason=%s",
            type(exc).__name__,
            reason,
        )
        return _record_synthetic_outcome(
            ok=False,
            latency_ms=(time.perf_counter() - started) * 1000.0,
            reason=reason,
            notify_on_failure=notify_on_failure,
        )


async def continuous_synthetic_login_loop(ready_event: Optional[threading.Event] = None) -> None:
    """Optional in-process 5-minute synthetic login loop when SYNTHETIC_LOGIN_ENABLED=true."""
    try:
        interval = max(
            60,
            min(3600, int(os.getenv("SYNTHETIC_LOGIN_INTERVAL_SECONDS", str(SYNTHETIC_DEFAULT_INTERVAL_SECONDS)))),
        )
    except ValueError:
        interval = SYNTHETIC_DEFAULT_INTERVAL_SECONDS

    if ready_event is not None:
        while not ready_event.is_set():
            await asyncio.sleep(2.0)

    await asyncio.sleep(20.0)

    while True:
        try:
            enabled = os.getenv("SYNTHETIC_LOGIN_ENABLED", "false").strip().lower() in {
                "1",
                "true",
                "yes",
            }
            if enabled and os.getenv("SYNTHETIC_LOGIN_EMAIL", "").strip() and os.getenv("SYNTHETIC_LOGIN_PASSWORD", "").strip():
                await asyncio.to_thread(run_synthetic_login_check_inprocess)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("synthetic_login_loop_error error_class=%s", type(exc).__name__)
        await asyncio.sleep(interval)
