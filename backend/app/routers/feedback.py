"""User feedback submission endpoint: persists to DB and emails support."""
from datetime import datetime, timezone
import logging
import re
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.brand import get_support_email
from app.db.models import UserFeedback, generate_uuid
from app.db.session import get_db
from app.models.user_models import UserProfile, UserRole
from app.routers.auth import get_current_user_from_header, require_roles
from app.services.email import render_feedback_email
from app.services.notifications.outbox import EmailCategory, enqueue_email
from app.services.rate_limit import get_client_ip, rate_limiter

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/feedback", tags=["Feedback"])

_SIMPLE_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class FeedbackCreateRequest(BaseModel):
    rating: int = Field(..., ge=1, le=5, description="Satisfaction rating from 1 to 5")
    message: str = Field(..., min_length=3, max_length=2000, description="User feedback message")
    contact: Optional[str] = Field(default=None, max_length=255, description="Optional email or phone for follow-up")
    page_path: Optional[str] = Field(default=None, max_length=255)
    language: Optional[str] = Field(default=None, max_length=16)

    @field_validator("message")
    @classmethod
    def _strip_message(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Please enter at least 3 characters of feedback.")
        return cleaned

    @field_validator("contact", "page_path", "language")
    @classmethod
    def _strip_optional(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class FeedbackCreateResponse(BaseModel):
    id: str
    rating: int
    email_delivery_status: str
    created_at: datetime
    message: str = "Thank you for your feedback."


class FeedbackListItem(BaseModel):
    id: str
    user_id: Optional[str]
    rating: int
    message: str
    contact: Optional[str]
    page_path: Optional[str]
    language: Optional[str]
    email_delivery_status: str
    created_at: datetime


def _resolve_optional_user(authorization: Optional[str]) -> Optional[UserProfile]:
    if not authorization:
        return None
    try:
        return get_current_user_from_header(authorization)
    except HTTPException:
        return None


def _pick_reply_to(contact: Optional[str], user: Optional[UserProfile]) -> Optional[str]:
    if contact and _SIMPLE_EMAIL_RE.match(contact):
        return contact
    if user and user.email and _SIMPLE_EMAIL_RE.match(user.email):
        return user.email
    return None


@router.post("", response_model=FeedbackCreateResponse, status_code=status.HTTP_201_CREATED)
def submit_feedback(
    payload: FeedbackCreateRequest,
    req: Request,
    background_tasks: BackgroundTasks,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Store user feedback in the database and enqueue support email notification via the outbox."""
    user = _resolve_optional_user(authorization)
    rate_key = f"user:{user.id}" if user else f"ip:{get_client_ip(req)}"
    rate_limiter.check("feedback_submit", rate_key, limit=10, window_seconds=3600)

    now = datetime.now(timezone.utc)
    feedback_id = generate_uuid()
    record = UserFeedback(
        id=feedback_id,
        user_id=user.id if user else None,
        rating=payload.rating,
        message=payload.message,
        contact=payload.contact,
        page_path=payload.page_path,
        language=payload.language,
        email_delivery_status="queued",
        created_at=now,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    support_email = get_support_email()
    subject, text_body, html_body = render_feedback_email(
        feedback_id=record.id,
        rating=record.rating,
        message=record.message,
        contact=record.contact,
        user_name=user.name if user else None,
        user_email=user.email if user else None,
        page_path=record.page_path,
        language=record.language,
    )
    reply_to = _pick_reply_to(record.contact, user)

    outbox_row = enqueue_email(
        db,
        category=EmailCategory.TRANSACTIONAL,
        to_address=support_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        reply_to=reply_to,
        language=record.language or "en",
        idempotency_key=f"feedback-support:{record.id}",
        priority=25,
        metadata={"event": "feedback_support", "feedback_id": record.id},
        background_tasks=background_tasks,
    )

    # H2: Also send a localized Matsya receipt email to the submitting user when an email address is available
    user_receipt_email = (
        user.email
        if (user and user.email)
        else (record.contact if (record.contact and _SIMPLE_EMAIL_RE.match(record.contact)) else None)
    )
    if user_receipt_email:
        from app.services.notifications.user_emails import enqueue_feedback_received_email

        enqueue_feedback_received_email(
            db,
            to_address=user_receipt_email,
            name=user.name if user else None,
            language=record.language or (user.preferred_language if user else "en"),
            rating=record.rating,
            feedback_id=record.id,
            user_id=user.id if user else None,
            background_tasks=background_tasks,
        )

    # H3: Also notify ADMIN_NOTIFY_EMAIL from alerts@matsya.app when distinct from support email
    from app.services.notifications.admin_alerts import (
        enqueue_admin_feedback_alert,
        get_admin_notify_email,
    )

    admin_email = get_admin_notify_email()
    if admin_email and admin_email.lower() != support_email.lower():
        enqueue_admin_feedback_alert(
            db,
            feedback_id=record.id,
            rating=record.rating,
            message=record.message,
            contact=record.contact,
            user_id=user.id if user else None,
            user_name=user.name if user else None,
            user_email=user.email if user else None,
            page_path=record.page_path,
            language=record.language,
            created_at=record.created_at,
            background_tasks=background_tasks,
        )

    delivery_status = "queued" if outbox_row.status == "pending" else outbox_row.status
    record.email_delivery_status = delivery_status
    db.add(record)
    db.commit()

    return FeedbackCreateResponse(
        id=record.id,
        rating=record.rating,
        email_delivery_status=delivery_status,
        created_at=record.created_at or now,
    )


@router.get("", response_model=list[FeedbackListItem])
def list_feedback(
    limit: int = 50,
    _admin: UserProfile = Depends(require_roles(UserRole.SUPER_ADMIN)),
    db: Session = Depends(get_db),
):
    """Admin-only view of recent user feedback submissions."""
    safe_limit = max(1, min(limit, 200))
    rows = (
        db.query(UserFeedback)
        .order_by(UserFeedback.created_at.desc())
        .limit(safe_limit)
        .all()
    )
    return [
        FeedbackListItem(
            id=row.id,
            user_id=row.user_id,
            rating=row.rating,
            message=row.message,
            contact=row.contact,
            page_path=row.page_path,
            language=row.language,
            email_delivery_status=row.email_delivery_status,
            created_at=row.created_at,
        )
        for row in rows
    ]
