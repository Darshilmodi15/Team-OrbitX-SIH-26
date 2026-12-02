"""
Notifications and Safety Alerts REST Router for Matsya (powered by ORCA).
"""
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.db.models import EmailOutbox
from app.db.session import get_db
from app.models.notification_models import (
    LocationAlertCheckRequest,
    NotificationSeverity,
    NotificationsResponse,
    SafetyNotification,
)
from app.models.user_models import UserProfile, UserRole
from app.routers.auth import get_current_user_from_header, get_optional_current_user, require_roles
from app.services.notifications import notification_service
from app.services.notifications.outbox import (
    get_user_preferences_payload,
    is_sandbox_mode,
    process_outbox_batch,
    update_user_preferences,
)
from app.services.notifications.push_service import (
    delete_push_subscription,
    get_push_config_status,
    save_push_subscription,
)
from app.services.rate_limit import get_client_ip, rate_limiter

router = APIRouter(prefix="/api/notifications", tags=["Safety Notifications & Alerts"])


class PushSubscriptionKeys(BaseModel):
    model_config = ConfigDict(extra="forbid")
    p256dh: str = Field(..., min_length=16, max_length=255)
    auth: str = Field(..., min_length=8, max_length=255)


class PushSubscribeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(..., min_length=10, max_length=1024)
    keys: PushSubscriptionKeys


class PushUnsubscribeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(..., min_length=10, max_length=1024)


class NotificationPreferencesUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_emails_enabled: Optional[bool] = None
    browser_chat_notifications_enabled: Optional[bool] = None


@router.get("/preferences")
def get_notification_preferences(
    user: UserProfile = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    """Returns user email & browser notification preferences (security/transactional cannot be muted)."""
    return get_user_preferences_payload(db, user.id)


@router.patch("/preferences")
def patch_notification_preferences(
    request: NotificationPreferencesUpdateRequest,
    user: UserProfile = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    """Updates mutable preferences (product emails and browser chat notifications only)."""
    return update_user_preferences(
        db,
        user.id,
        product_emails_enabled=request.product_emails_enabled,
        browser_chat_notifications_enabled=request.browser_chat_notifications_enabled,
    )


@router.get("/admin/outbox")
def list_email_outbox(
    status_filter: Optional[str] = Query(None, alias="status"),
    category: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    _admin: UserProfile = Depends(require_roles(UserRole.SUPER_ADMIN)),
    db: Session = Depends(get_db),
):
    """Admin view of durable email outbox entries (sandbox/pending/sent/dead)."""
    query = db.query(EmailOutbox)
    if status_filter:
        query = query.filter(EmailOutbox.status == status_filter.strip().lower())
    if category:
        query = query.filter(EmailOutbox.category == category.strip().lower())
    rows = query.order_by(EmailOutbox.created_at.desc()).limit(limit).all()
    return {
        "sandbox_mode": is_sandbox_mode(),
        "items": [
            {
                "id": r.id,
                "category": r.category,
                "priority": r.priority,
                "to_address": r.to_address,
                "from_address": r.from_address,
                "subject": r.subject,
                "language": r.language,
                "status": r.status,
                "attempts": r.attempts,
                "max_attempts": r.max_attempts,
                "last_error": r.last_error,
                "provider": r.provider,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "sent_at": r.sent_at.isoformat() if r.sent_at else None,
            }
            for r in rows
        ],
    }


@router.post("/admin/outbox/process")
def trigger_outbox_drain(
    limit: int = Query(25, ge=1, le=100),
    _admin: UserProfile = Depends(require_roles(UserRole.SUPER_ADMIN)),
    db: Session = Depends(get_db),
):
    """Manually trigger one outbox worker drain batch (SUPER_ADMIN only)."""
    return process_outbox_batch(db, limit=limit).to_dict()


@router.get("/push/config")
def get_push_configuration():
    """Returns Web Push VAPID public availability (never exposes private key)."""
    return get_push_config_status()


@router.post("/push/subscribe")
def subscribe_web_push(
    request: PushSubscribeRequest,
    req: Request,
    user: UserProfile = Depends(get_current_user_from_header),
):
    """Stores a browser Web Push subscription for the authenticated user."""
    try:
        return save_push_subscription(
            user_id=user.id,
            endpoint=request.endpoint,
            p256dh=request.keys.p256dh,
            auth=request.keys.auth,
            user_agent=req.headers.get("user-agent", "")[:512],
        )
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))


@router.delete("/push/subscribe")
def unsubscribe_web_push(
    request: PushUnsubscribeRequest,
    user: UserProfile = Depends(get_current_user_from_header),
):
    """Removes a stored Web Push subscription for the authenticated user."""
    removed = delete_push_subscription(user.id, request.endpoint)
    return {"status": "removed" if removed else "not_found"}


class SystemNoticeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(..., min_length=2, max_length=255)
    message: str = Field(..., min_length=2, max_length=2000)
    severity: NotificationSeverity = NotificationSeverity.INFO
    user_id: Optional[str] = None
    action_link: Optional[str] = Field(default=None, max_length=500)


@router.post("/system", response_model=SafetyNotification, status_code=status.HTTP_201_CREATED)
def publish_system_notice(
    request: SystemNoticeCreateRequest,
    _actor: UserProfile = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.GOVERNMENT)),
):
    """Publishes a durable system notice to the in-app notification centre (global or targeted)."""
    return notification_service.create_system_notice(
        title=request.title,
        message=request.message,
        severity=request.severity,
        user_id=request.user_id,
        action_link=request.action_link,
    )


@router.get("", response_model=NotificationsResponse)
def get_notifications(
    user_id: Optional[str] = Query(None, description="Optional user identifier (ignored in favor of verified JWT identity)"),
    category: Optional[str] = Query(None, description="Optional category filter (SOS, WEATHER, GEOFENCE, GOVERNMENT, SYSTEM)"),
    unread_only: bool = Query(False, description="Return only unread notifications"),
    authorization: Optional[str] = Header(None),
):
    """
    Retrieves active coastal safety notifications, unread count, and regional advisories.
    Identity is derived strictly from the authenticated JWT. Unauthenticated callers receive only global broadcast alerts.
    """
    user = get_optional_current_user(authorization)
    resolved_uid = user.id if user else None

    return notification_service.get_notifications_for_user(
        resolved_uid,
        category=category,
        unread_only=unread_only,
    )


@router.patch("/{notification_id}/read", response_model=SafetyNotification)
def mark_notification_read(
    notification_id: str,
    user: UserProfile = Depends(get_current_user_from_header),
):
    """
    Marks a specific notification as read for the authenticated user.
    """
    notif = notification_service.mark_as_read(notification_id, user_id=user.id)
    if not notif:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    return notif


@router.post("/read-all")
def mark_all_notifications_read(
    user_id: Optional[str] = Query(None),
    authorization: Optional[str] = Header(None),
):
    """
    Marks all notifications as read for current authenticated user.
    """
    user = get_optional_current_user(authorization)
    resolved_uid = user.id if user else None

    if not resolved_uid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required to mark notifications as read.",
        )

    count = notification_service.mark_all_as_read(resolved_uid)
    return {"status": "ok", "marked_read_count": count}


@router.post("/check", response_model=NotificationsResponse)
def check_location_alerts(
    request: LocationAlertCheckRequest,
    req: Request,
    authorization: Optional[str] = Header(None),
):
    """
    Evaluates current GPS coordinates against IMBL, MPAs, wave risk thresholds,
    and trajectory anomalies. Returns updated list of notifications.
    """
    user = get_optional_current_user(authorization)
    resolved_uid = user.id if user else None
    rate_key = f"user:{resolved_uid}" if resolved_uid else f"ip:{get_client_ip(req)}"
    rate_limiter.check("notifications_check", rate_key, limit=60, window_seconds=60)

    if resolved_uid:
        notification_service.evaluate_location_alerts(
            lat=request.lat,
            lon=request.lon,
            previous_lat=request.previous_lat,
            previous_lon=request.previous_lon,
            user_id=resolved_uid,
            persist=True,
        )
        return notification_service.get_notifications_for_user(resolved_uid)

    ephemeral = notification_service.evaluate_location_alerts(
        lat=request.lat,
        lon=request.lon,
        previous_lat=request.previous_lat,
        previous_lon=request.previous_lon,
        user_id=None,
        persist=False,
    )
    existing = notification_service.get_notifications_for_user(None)
    combined = ephemeral + existing.notifications
    combined.sort(key=lambda x: x.timestamp, reverse=True)
    return NotificationsResponse(
        unread_count=sum(1 for n in combined if not n.is_read),
        notifications=combined,
    )
