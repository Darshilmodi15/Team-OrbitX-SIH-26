"""
Emergency Services and Maritime SOS Distress REST Router for Matsya (powered by ORCA).
"""
from typing import List, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status

from app.models.emergency_models import (
    EmergencyContact,
    SOSBroadcastRequest,
    SOSBroadcastResponse,
    SOSStatusUpdate,
    SOSDetailsUpdate,
)
from app.services.emergency import emergency_service
from app.models.user_models import UserProfile, UserRole
from app.routers.auth import get_current_user_from_header, require_roles
from app.services.rate_limit import rate_limiter

router = APIRouter(prefix="/api/emergency", tags=["Maritime Emergency Services & SOS"])


@router.get("/contacts", response_model=List[EmergencyContact])
def get_emergency_contacts(
    region: Optional[str] = Query(None, description="Optional coastal state filter (e.g. 'Gujarat', 'Maharashtra', 'Kerala')")
):
    """
    Returns official 24x7 maritime distress helplines (Indian Coast Guard 1554, Coastal Police 1093, NDRF 1078)
    and regional coastal police stations.
    """
    return emergency_service.get_all_emergency_contacts(region)


@router.post("/sos", response_model=SOSBroadcastResponse, status_code=status.HTTP_201_CREATED)
def trigger_sos_broadcast(
    request: SOSBroadcastRequest,
    background_tasks: BackgroundTasks,
    user: UserProfile = Depends(get_current_user_from_header),
):
    """
    Triggers an instant SOS distress broadcast. Routes coordinates to MRCC Mumbai, Chennai, or Port Blair,
    logs beacon telemetry, and returns IMO-standard MAYDAY VHF Channel 16 transcript and hotlines.
    """
    rate_limiter.check("sos_broadcast", user.id, limit=5, window_seconds=60)
    if request.is_simulation:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="SOS_DISABLED_IN_SIMULATION",
        )
    if request.location_source == "selected":
        # A saved selection is owner-scoped. Do not accept an old tab's coordinates
        # after this account changes its location on another device.
        from app.db.session import get_db_context
        from app.db.models import UserLocation
        with get_db_context() as db:
            row = db.query(UserLocation).filter(UserLocation.user_id == user.id, UserLocation.is_coastal.is_(True)).order_by(UserLocation.created_at.desc(), UserLocation.id.desc()).first()
            if row is None or (row.latitude, row.longitude) != (request.lat, request.lon):
                raise HTTPException(status_code=409, detail="SOS_SELECTED_LOCATION_CHANGED")
    response = emergency_service.broadcast_sos(request, user_id=user.id, reporter_user=user)
    from app.db.session import get_db_context
    from app.services.notifications import notification_service
    from app.services.notifications.admin_alerts import enqueue_admin_sos_alert
    from app.services.notifications.user_emails import enqueue_sos_recorded_receipt

    try:
        notification_service.create_sos_notification(
            user_id=user.id,
            sos_id=response.sos_id,
            status_label=response.status,
            assigned_mrcc=response.assigned_mrcc,
        )
    except Exception:
        pass

    with get_db_context() as db:
        if user.email:
            enqueue_sos_recorded_receipt(
                db,
                user_id=user.id,
                to_address=user.email,
                name=user.name,
                language=user.preferred_language,
                sos_id=response.sos_id,
                lat=request.lat,
                lon=request.lon,
                assigned_mrcc=response.assigned_mrcc,
                background_tasks=background_tasks,
                commit=False,
            )
        enqueue_admin_sos_alert(
            db,
            sos_id=response.sos_id,
            reporter_name=user.name,
            reporter_email=user.email,
            contact_phone=request.contact_phone or user.mobile_number,
            phone_verified=bool(getattr(user, "phone_verified", False)),
            lat=request.lat,
            lon=request.lon,
            accuracy_m=request.accuracy_m,
            vessel_name=request.vessel_name or "Fishing Craft / Motor Vessel",
            crew_count=request.crew_count,
            emergency_nature=str(request.emergency_nature.value if hasattr(request.emergency_nature, "value") else request.emergency_nature),
            assigned_mrcc=response.assigned_mrcc,
            notes=request.notes,
            background_tasks=background_tasks,
            commit=False,
        )
    return response


@router.get("/sos/active", response_model=List[SOSBroadcastResponse])
def get_active_sos_distress_beacons(_user: UserProfile = Depends(require_roles(UserRole.GOVERNMENT, UserRole.SUPER_ADMIN))):
    """
    Returns active SOS distress broadcasts for maritime and fisheries monitoring desks.
    """
    return emergency_service.get_active_sos()


@router.patch("/sos/{sos_id}/status", response_model=SOSBroadcastResponse)
def update_sos_status(sos_id: str, request: SOSStatusUpdate, _user: UserProfile = Depends(require_roles(UserRole.GOVERNMENT, UserRole.SUPER_ADMIN))):
    result = emergency_service.update_status(sos_id, request.status)
    if not result:
        raise HTTPException(status_code=404, detail="SOS request not found")
    try:
        from app.db.models import SOSRequest as DBSOSRequest
        from app.db.session import get_db_context
        from app.services.notifications import notification_service

        sos_owner_id: Optional[str] = None
        with get_db_context() as db:
            row = db.query(DBSOSRequest).filter(DBSOSRequest.id == sos_id).first()
            if row is not None:
                sos_owner_id = row.user_id
        if sos_owner_id:
            notification_service.create_sos_notification(
                user_id=sos_owner_id,
                sos_id=sos_id,
                status_label=request.status,
                assigned_mrcc=result.assigned_mrcc,
            )
    except Exception:
        pass
    return result


@router.patch("/sos/{sos_id}/details", response_model=SOSBroadcastResponse)
def update_own_sos_details(sos_id: str, request: SOSDetailsUpdate, user: UserProfile = Depends(get_current_user_from_header)):
    result = emergency_service.update_details(sos_id, user.id, request)
    if result is None:
        raise HTTPException(status_code=404, detail="SOS request not found")
    return result
