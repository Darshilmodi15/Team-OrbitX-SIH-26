"""External 5-minute synthetic health + login probe for Matsya API (I1).

Usage:
    MATSYA_API_BASE_URL=https://api.matsya.app \
    SYNTHETIC_LOGIN_EMAIL=monitor@matsya.app \
    SYNTHETIC_LOGIN_PASSWORD=... \
    RESEND_API_KEY=... \
    ADMIN_NOTIFY_EMAIL=darshil@matsya.app \
    python -m scripts.synthetic_login_check

Checks:
  1. GET /health returns HTTP 200 and status == "healthy"
  2. POST /api/auth/login with test account returns HTTP 200 + access_token
  3. GET /api/user/profile with token returns HTTP 200 + matching email
  4. POST /api/auth/logout cleans up the temporary session

If any step fails, sends a direct Resend alert email (without ever logging the
password) to ADMIN_NOTIFY_EMAIL and exits with status 1.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import sys
import time
from typing import Optional
import httpx

RESEND_EMAILS_URL = "https://api.resend.com/emails"


def _send_direct_resend_alert(subject: str, body: str) -> str:
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    to_addr = os.getenv("ADMIN_NOTIFY_EMAIL", "").strip()
    from_addr = os.getenv("ADMIN_ALERT_FROM", "Matsya Alerts <alerts@matsya.app>").strip()
    if not api_key or not to_addr:
        return "skipped_missing_alert_env"
    try:
        with httpx.Client(timeout=10.0, verify=True) as client:
            resp = client.post(
                RESEND_EMAILS_URL,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"from": from_addr, "to": [to_addr], "subject": subject, "text": body},
            )
        return "sent" if 200 <= resp.status_code < 300 else f"http_{resp.status_code}"
    except Exception as exc:
        return f"error_{type(exc).__name__}"


def run_probe(
    *,
    base_url: str,
    email: str,
    password: str,
    timeout_seconds: float = 20.0,
    send_alert: bool = True,
) -> tuple[bool, dict]:
    base = base_url.rstrip("/")
    started = time.perf_counter()
    checked_at = datetime.now(timezone.utc).isoformat()
    failure_reason: Optional[str] = None
    health_ms: Optional[float] = None
    login_ms: Optional[float] = None

    try:
        with httpx.Client(timeout=timeout_seconds, verify=True) as client:
            # 1. /health
            t0 = time.perf_counter()
            health_resp = client.get(f"{base}/health")
            health_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if health_resp.status_code != 200:
                failure_reason = f"HEALTH_HTTP_{health_resp.status_code}"
            else:
                health_data = health_resp.json()
                if health_data.get("status") != "healthy":
                    failure_reason = f"HEALTH_STATUS_{health_data.get('status', 'unknown')}"

            # 2. /api/auth/login
            token: Optional[str] = None
            if failure_reason is None:
                t1 = time.perf_counter()
                login_resp = client.post(
                    f"{base}/api/auth/login",
                    json={"email_or_phone": email, "password": password},
                    headers={"User-Agent": "Matsya-ExternalSyntheticMonitor/1.0"},
                )
                login_ms = round((time.perf_counter() - t1) * 1000.0, 2)
                if login_resp.status_code != 200:
                    failure_reason = f"LOGIN_HTTP_{login_resp.status_code}"
                else:
                    login_data = login_resp.json()
                    token = login_data.get("access_token")
                    if not token:
                        failure_reason = "LOGIN_MISSING_TOKEN"

            # 3. /api/user/profile
            if failure_reason is None and token:
                prof_resp = client.get(
                    f"{base}/api/user/profile",
                    headers={"Authorization": f"Bearer {token}"},
                )
                if prof_resp.status_code != 200:
                    failure_reason = f"PROFILE_HTTP_{prof_resp.status_code}"
                else:
                    prof_email = str(prof_resp.json().get("email") or "").strip().lower()
                    if prof_email != email.strip().lower():
                        failure_reason = "PROFILE_EMAIL_MISMATCH"

            # 4. /api/auth/logout cleanup (best-effort)
            if token:
                try:
                    client.post(
                        f"{base}/api/auth/logout",
                        headers={"Authorization": f"Bearer {token}"},
                    )
                except Exception:
                    pass
    except Exception as exc:
        failure_reason = f"NETWORK_{type(exc).__name__}"

    total_ms = round((time.perf_counter() - started) * 1000.0, 2)
    ok = failure_reason is None
    alert_result = "not_needed"
    if not ok and send_alert:
        alert_result = _send_direct_resend_alert(
            subject=f"[Matsya ALERT] External synthetic login FAILED ({failure_reason})",
            body=(
                f"Matsya external 5-minute synthetic check failed.\n\n"
                f"Target: {base}\n"
                f"Time (UTC): {checked_at}\n"
                f"Reason: {failure_reason}\n"
                f"Health latency: {health_ms} ms\n"
                f"Login latency: {login_ms} ms\n"
                f"Total latency: {total_ms} ms\n"
            ),
        )

    summary = {
        "ok": ok,
        "target": base,
        "checked_at": checked_at,
        "reason": failure_reason,
        "health_ms": health_ms,
        "login_ms": login_ms,
        "total_ms": total_ms,
        "alert_status": alert_result,
    }
    return ok, summary


def main() -> int:
    base_url = os.getenv("MATSYA_API_BASE_URL", "https://api.matsya.app").strip()
    email = os.getenv("SYNTHETIC_LOGIN_EMAIL", "").strip()
    password = os.getenv("SYNTHETIC_LOGIN_PASSWORD", "")
    if not email or not password:
        print(json.dumps({"ok": False, "reason": "SYNTHETIC_CREDENTIALS_NOT_SET"}))
        return 2
    ok, summary = run_probe(base_url=base_url, email=email, password=password)
    print(json.dumps(summary))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
