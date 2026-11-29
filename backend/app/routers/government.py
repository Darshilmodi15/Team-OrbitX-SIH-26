"""
Government Announcements, Circulars, Policy Documents, and Officer Portal REST Router for Matsya (powered by ORCA).
"""
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.models.government_models import (
    CreateAnnouncementRequest,
    GovernmentAnnouncement,
    GovernmentDocument,
)
from app.services.government import government_service
from app.services.emergency import emergency_service
from app.models.user_models import UserProfile, UserRole
from app.routers.auth import require_roles
from app.services.rate_limit import rate_limiter

router = APIRouter(prefix="/api/government", tags=["Government Circulars & Policy Portal"])
officer_router = APIRouter(prefix="/api/officer", tags=["Coastal Officer Portal"])


@officer_router.get("/overview")
def get_officer_overview(user: UserProfile = Depends(require_roles(UserRole.GOVERNMENT))) -> Dict[str, Any]:
    """Backend-enforced GOVERNMENT officer portal gate and operational desk summary."""
    rate_limiter.check("officer-overview", user.id, limit=60)
    active_sos = emergency_service.get_active_sos()
    announcements = government_service.get_announcements(state=user.operational_region)
    return {
        "portal": "officer",
        "authorized_role": "GOVERNMENT",
        "officer_name": user.name,
        "operational_region": user.operational_region or "All India Coastal Belt",
        "active_sos_count": len(active_sos),
        "received_sos_count": sum(1 for item in active_sos if item.status == "RECEIVED"),
        "responding_sos_count": sum(1 for item in active_sos if item.status == "RESPONDING"),
        "active_announcements_count": len(announcements),
    }


@router.get("/announcements", response_model=List[GovernmentAnnouncement])
def list_government_announcements(
    state: Optional[str] = Query(None, description="Filter by coastal state or jurisdiction (e.g. 'Gujarat', 'Maharashtra')"),
    category: Optional[str] = Query(None, description="Filter by announcement category"),
    urgent_only: bool = Query(False, description="Whether to only return urgent high-priority advisories"),
):
    """
    Returns official government announcements from Ministry of Fisheries, Coast Guard, IMD, and State departments.
    """
    return government_service.get_announcements(state=state, category=category, urgent_only=urgent_only)


@router.get("/announcements/{announcement_id}", response_model=GovernmentAnnouncement)
def get_announcement_details(announcement_id: str):
    """
    Retrieves full gazette text and metadata for a specific announcement.
    """
    ann = government_service.get_announcement_by_id(announcement_id)
    if not ann:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Announcement not found")
    return ann


@router.post("/announcements", response_model=GovernmentAnnouncement, status_code=status.HTTP_201_CREATED)
def publish_government_announcement(request: CreateAnnouncementRequest, _user: UserProfile = Depends(require_roles(UserRole.GOVERNMENT, UserRole.SUPER_ADMIN))):
    """
    Publishes a new official government circular (Available to Government Officers & Administrators).
    """
    return government_service.create_announcement(request, published_by=_user.id)


@router.get("/documents", response_model=List[GovernmentDocument])
def list_government_documents():
    """
    Returns official guidelines, PMMSY policy handbooks, and maritime regulations.
    """
    return government_service.get_documents()
