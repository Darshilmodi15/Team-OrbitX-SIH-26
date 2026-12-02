"""
Super Admin Diagnostics, User Fleet Management, and Historical Marine REST Router for Matsya (powered by ORCA).
"""
from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict

from app.models.admin_models import HistoricalMarineComparison, SystemHealthStatus
from app.models.user_models import UserProfile, UserRole
from app.services.admin import admin_service
from app.services.auth import auth_service
from app.routers.auth import require_roles
from app.services.rate_limit import rate_limiter

router = APIRouter(tags=["Super Admin & Historical Comparisons"])


class UpdateRoleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: UserRole


@router.get("/api/admin/overview")
def get_admin_overview(_user: UserProfile = Depends(require_roles(UserRole.SUPER_ADMIN))) -> Dict[str, Any]:
    """Backend-enforced SUPER_ADMIN portal gate and live summary counts."""
    rate_limiter.check("admin-overview", _user.id, limit=60)
    return admin_service.get_admin_overview()


@router.get("/api/admin/system-health", response_model=SystemHealthStatus)
def get_system_health(_user: UserProfile = Depends(require_roles(UserRole.SUPER_ADMIN))):
    """
    Returns real-time service health, upstream latencies, memory footprint, and active SOS beacons.
    """
    rate_limiter.check("admin-health", _user.id, limit=60)
    return admin_service.get_system_health()


@router.get("/api/admin/users", response_model=List[UserProfile])
def get_all_registered_users(_user: UserProfile = Depends(require_roles(UserRole.SUPER_ADMIN))):
    """
    Returns list of all registered vessel owners, fishermen, and officers.
    """
    rate_limiter.check("admin-users", _user.id, limit=60)
    return auth_service.list_all_users()


@router.patch("/api/admin/users/{user_id}/role", response_model=UserProfile)
def update_user_role(user_id: str, request: UpdateRoleRequest, _user: UserProfile = Depends(require_roles(UserRole.SUPER_ADMIN))):
    """
    Elevates or changes a user account role (USER -> GOVERNMENT -> SUPER_ADMIN).
    """
    rate_limiter.check("admin-role-patch", _user.id, limit=20)
    try:
        updated = auth_service.update_role_safely(user_id, request.role)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return updated


@router.get("/api/admin/failed-logins")
def get_admin_failed_logins(
    hours: int = Query(24, ge=1, le=720),
    limit: int = Query(50, ge=1, le=200),
    _user: UserProfile = Depends(require_roles(UserRole.SUPER_ADMIN)),
):
    """Failed-login count and recent failure telemetry for the Admin Portal (never passwords) (I3)."""
    from app.db.session import get_db_context
    from app.services.auth.failed_logins import get_failed_login_summary

    rate_limiter.check("admin-failed-logins", _user.id, limit=60)
    with get_db_context() as db:
        return get_failed_login_summary(db, window_hours=hours, recent_limit=limit)


@router.get("/api/admin/chat-misuse")
def list_flagged_chat_misuse(
    limit: int = Query(50, ge=1, le=200),
    _user: UserProfile = Depends(require_roles(UserRole.SUPER_ADMIN)),
):
    """Admin review queue for flagged chat misuse messages (H4 — never bans silently)."""
    from app.db.models import ChatMisuseLog, User
    from app.db.session import get_db_context

    rate_limiter.check("admin-misuse-list", _user.id, limit=60)
    with get_db_context() as db:
        rows = (
            db.query(ChatMisuseLog, User)
            .join(User, User.id == ChatMisuseLog.user_id)
            .order_by(ChatMisuseLog.created_at.desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "id": log.id,
                "user_id": log.user_id,
                "user_name": u.name,
                "user_email": u.email,
                "conversation_id": log.conversation_id,
                "reason": log.reason,
                "excerpt": log.excerpt,
                "warning_email_sent": bool(log.warning_email_sent),
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
            for log, u in rows
        ]


@router.get("/api/marine/historical-comparison", response_model=HistoricalMarineComparison)
def get_historical_marine_comparison(
    lat: float = Query(18.9220, ge=-90, le=90, allow_inf_nan=False, description="Latitude"),
    lon: float = Query(72.8347, ge=-180, le=180, allow_inf_nan=False, description="Longitude"),
    period_hours: int = Query(24, ge=1, le=720, description="Comparison window in hours (1 to 720)"),
):
    """
    Returns Before-vs-After oceanographic comparison metrics and trend diagnosis.
    """
    return admin_service.get_historical_comparison(lat=lat, lon=lon, period_hours=period_hours)
