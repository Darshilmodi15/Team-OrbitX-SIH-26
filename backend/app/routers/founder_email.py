"""Resend bounce/complaint webhook handler, user email opt-out, and admin founder-email job controls."""
from __future__ import annotations

import hmac
import json
import os
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.user_models import UserProfile, UserRole
from app.routers.auth import get_current_user_from_header, require_roles
from app.services.founder_email import (
    process_resend_webhook_event,
    run_founder_email_batch,
    set_user_email_opt_out,
    verify_resend_webhook_signature,
)
from app.services.rate_limit import get_client_ip, rate_limiter

router = APIRouter(tags=["Founder Email & Webhooks"])


class EmailPreferenceUpdateRequest(BaseModel):
    email_opted_out: bool


class AdminOptOutRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    reason: str = Field(default="user_stop", max_length=64)


def _is_production() -> bool:
    env = (os.getenv("APP_ENV") or os.getenv("ENVIRONMENT", "development")).strip().lower()
    return env in {"production", "prod"}


@router.post("/api/webhooks/resend")
async def resend_webhook(request: Request, db: Session = Depends(get_db)):
    """Receive Resend bounce/complaint webhooks and suppress opted-out/bounced addresses permanently."""
    rate_limiter.check("resend_webhook", get_client_ip(request), limit=120, window_seconds=60)
    raw_body = await request.body()

    webhook_secret = os.getenv("RESEND_WEBHOOK_SECRET", "").strip()
    if webhook_secret:
        if not verify_resend_webhook_signature(raw_body, request.headers, webhook_secret):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Resend webhook signature.",
            )
    elif _is_production():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="RESEND_WEBHOOK_SECRET is not configured.",
        )

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Malformed webhook JSON payload.",
        ) from exc

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook payload must be a JSON object.",
        )

    return process_resend_webhook_event(db, payload)


@router.patch("/api/user/email-preferences")
def update_user_email_preferences(
    payload: EmailPreferenceUpdateRequest,
    user: UserProfile = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    """Allow an authenticated user to opt out of (or re-enable) optional founder feedback emails."""
    rate_limiter.check("email_prefs", user.id, limit=20, window_seconds=300)
    reason = "user_settings" if payload.email_opted_out else None
    set_user_email_opt_out(
        db,
        user_id=user.id,
        opted_out=payload.email_opted_out,
        reason=reason,
    )
    return {"email_opted_out": payload.email_opted_out}


@router.post("/api/admin/founder-emails/run")
def trigger_founder_email_run(
    dry_run: bool = False,
    authorization: Optional[str] = Header(None),
    x_cron_secret: Optional[str] = Header(None, alias="X-Cron-Secret"),
    db: Session = Depends(get_db),
):
    """Trigger the daily founder-email pass via SUPER_ADMIN JWT or X-Cron-Secret header."""
    cron_secret = os.getenv("FOUNDER_EMAIL_CRON_SECRET", "").strip()
    authorized_by_cron = bool(
        cron_secret and x_cron_secret and hmac.compare_digest(cron_secret, x_cron_secret.strip())
    )
    if not authorized_by_cron:
        user = get_current_user_from_header(authorization)
        if user.role != UserRole.SUPER_ADMIN:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions.",
            )

    result = run_founder_email_batch(db, dry_run=dry_run)
    return result.to_dict()


@router.post("/api/admin/founder-emails/opt-out")
def admin_opt_out_email(
    payload: AdminOptOutRequest,
    _admin: UserProfile = Depends(require_roles(UserRole.SUPER_ADMIN)),
    db: Session = Depends(get_db),
):
    """Manually mark an email address as opted out (e.g. after a user replies 'stop')."""
    updated = set_user_email_opt_out(
        db,
        email=payload.email,
        opted_out=True,
        reason=payload.reason.strip() or "user_stop",
    )
    return {"email": payload.email.strip().lower(), "opted_out": True, "updated": updated}
