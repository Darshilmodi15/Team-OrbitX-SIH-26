"""
Location, Coastal Area Verification, and Explicit-Consent Live Sharing Router for Matsya (powered by ORCA).
"""
from datetime import datetime, timedelta, timezone
from typing import List, Optional
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from app.models.user_models import (
    LocationValidationRequest,
    LocationValidationResponse,
    UserProfile,
)
from app.routers.auth import get_current_user_from_header
from app.services.location import location_service
from app.services.rate_limit import rate_limiter

router = APIRouter(prefix="/api/location", tags=["Location & Coastal Verification"])

DEFAULT_LIVE_DURATION_MINUTES = 120
MIN_LIVE_DURATION_MINUTES = 15
MAX_LIVE_DURATION_MINUTES = 480
EXPIRED_TRACK_RETENTION_HOURS = 24


def _as_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc) if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _parse_optional_timestamp(raw: Optional[str], fallback: datetime) -> datetime:
    if not raw:
        return fallback
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return _as_utc(parsed)
    except ValueError:
        return fallback


class LiveLocationPoint(BaseModel):
    lat: float
    lon: float
    accuracy_m: Optional[float] = None
    speed_mps: Optional[float] = None
    heading_deg: Optional[float] = None
    recorded_at: str


class LiveLocationStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consent_confirmed: bool = Field(
        ...,
        description="User must explicitly confirm consent before starting live location sharing.",
    )
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    accuracy_m: Optional[float] = Field(default=None, ge=0, le=100000)
    speed_mps: Optional[float] = Field(default=None, ge=0, le=200)
    heading_deg: Optional[float] = Field(default=None, ge=0, le=360)
    recorded_at: Optional[str] = Field(default=None, max_length=64)
    duration_minutes: int = Field(
        default=DEFAULT_LIVE_DURATION_MINUTES,
        ge=MIN_LIVE_DURATION_MINUTES,
        le=MAX_LIVE_DURATION_MINUTES,
        description="Automatic expiry window for stored live track points.",
    )


class LiveLocationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str = Field(..., min_length=8, max_length=64)
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    accuracy_m: Optional[float] = Field(default=None, ge=0, le=100000)
    speed_mps: Optional[float] = Field(default=None, ge=0, le=200)
    heading_deg: Optional[float] = Field(default=None, ge=0, le=360)
    recorded_at: Optional[str] = Field(default=None, max_length=64)


class LiveLocationStopRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: Optional[str] = Field(default=None, min_length=8, max_length=64)


class LiveLocationSessionResponse(BaseModel):
    is_active: bool
    session_id: Optional[str] = None
    expires_at: Optional[str] = None
    point_count: int = 0
    latest_point: Optional[LiveLocationPoint] = None
    trail: List[LiveLocationPoint] = Field(default_factory=list)


def _row_to_point(row) -> LiveLocationPoint:
    return LiveLocationPoint(
        lat=row.latitude,
        lon=row.longitude,
        accuracy_m=row.accuracy_m,
        speed_mps=row.speed_mps,
        heading_deg=row.heading_deg,
        recorded_at=_as_utc(row.recorded_at).isoformat(),
    )


@router.post("/validate", response_model=LocationValidationResponse)
def validate_coordinates(request: LocationValidationRequest):
    """
    Validates user GPS or selected coordinates against India boundary and coastal intelligence belt.

    Returns whether location is within India and within supported coastal range (<= 100 km).
    """
    return location_service.validate_location(
        lat=request.lat,
        lon=request.lon,
        accuracy_m=request.accuracy_m,
    )


@router.post("/update", response_model=LocationValidationResponse)
def update_user_location(
    request: LocationValidationRequest,
    user: UserProfile = Depends(get_current_user_from_header),
):
    """
    Updates active location telemetry for authenticated user session.
    """
    return location_service.validate_location(
        lat=request.lat,
        lon=request.lon,
        accuracy_m=request.accuracy_m,
        user_id=user.id,
    )


@router.get("/current")
def get_current_location(
    user: UserProfile = Depends(get_current_user_from_header),
):
    """
    Retrieves current validated location and coastal advisory status.
    """
    from app.db.session import get_db_context
    from app.db.models import UserLocation

    with get_db_context() as db:
        row = (
            db.query(UserLocation)
            .filter(UserLocation.user_id == user.id, UserLocation.is_coastal.is_(True))
            .order_by(UserLocation.created_at.desc(), UserLocation.id.desc())
            .first()
        )
        if row is None:
            return None
        return location_service.validate_location(row.latitude, row.longitude).model_dump()


@router.post(
    "/live/start",
    response_model=LiveLocationSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def start_live_location_sharing(
    request: LiveLocationStartRequest,
    background_tasks: BackgroundTasks,
    user: UserProfile = Depends(get_current_user_from_header),
):
    """Start an explicit-consent live GPS sharing session with automatic expiry."""
    if not request.consent_confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="LIVE_CONSENT_REQUIRED",
        )
    rate_limiter.check("live_location_start", user.id, limit=20, window_seconds=300)

    from app.db.models import LiveLocationTrack
    from app.db.session import get_db_context

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=request.duration_minutes)
    recorded_at = _parse_optional_timestamp(request.recorded_at, now)
    session_id = f"LIVE-{uuid.uuid4().hex[:12].upper()}"
    prune_cutoff = now - timedelta(hours=EXPIRED_TRACK_RETENTION_HOURS)

    with get_db_context() as db:
        # Clean up stale expired rows older than retention cutoff
        db.query(LiveLocationTrack).filter(
            LiveLocationTrack.user_id == user.id,
            LiveLocationTrack.expires_at < prune_cutoff,
        ).delete(synchronize_session=False)

        # Deactivate any prior active live sessions for this account
        db.query(LiveLocationTrack).filter(
            LiveLocationTrack.user_id == user.id,
            LiveLocationTrack.is_active.is_(True),
        ).update({"is_active": False, "stopped_at": now}, synchronize_session=False)

        row = LiveLocationTrack(
            id=str(uuid.uuid4()),
            session_id=session_id,
            user_id=user.id,
            latitude=request.lat,
            longitude=request.lon,
            accuracy_m=request.accuracy_m,
            speed_mps=request.speed_mps,
            heading_deg=request.heading_deg,
            recorded_at=recorded_at,
            expires_at=expires_at,
            is_active=True,
            created_at=now,
        )
        db.add(row)
        db.flush()
        point = _row_to_point(row)
        if user.email:
            from app.services.notifications.user_emails import enqueue_location_shared_receipt

            enqueue_location_shared_receipt(
                db,
                user_id=user.id,
                to_address=user.email,
                name=user.name,
                language=user.preferred_language,
                lat=request.lat,
                lon=request.lon,
                accuracy_m=request.accuracy_m,
                shared_at=recorded_at,
                session_id=session_id,
                background_tasks=background_tasks,
                commit=False,
            )

    return LiveLocationSessionResponse(
        is_active=True,
        session_id=session_id,
        expires_at=expires_at.isoformat(),
        point_count=1,
        latest_point=point,
        trail=[point],
    )


@router.post("/live/update", response_model=LiveLocationSessionResponse)
def update_live_location_sharing(
    request: LiveLocationUpdateRequest,
    user: UserProfile = Depends(get_current_user_from_header),
):
    """Append a periodic GPS track point to an active live sharing session."""
    rate_limiter.check("live_location_update", user.id, limit=60, window_seconds=60)

    from app.db.models import LiveLocationTrack
    from app.db.session import get_db_context

    now = datetime.now(timezone.utc)
    recorded_at = _parse_optional_timestamp(request.recorded_at, now)

    with get_db_context() as db:
        existing = (
            db.query(LiveLocationTrack)
            .filter(
                LiveLocationTrack.session_id == request.session_id,
                LiveLocationTrack.user_id == user.id,
                LiveLocationTrack.is_active.is_(True),
            )
            .order_by(LiveLocationTrack.created_at.desc())
            .first()
        )
        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="LIVE_SESSION_NOT_FOUND",
            )

        expires_at = _as_utc(existing.expires_at)
        if expires_at <= now:
            db.query(LiveLocationTrack).filter(
                LiveLocationTrack.session_id == request.session_id,
                LiveLocationTrack.user_id == user.id,
                LiveLocationTrack.is_active.is_(True),
            ).update({"is_active": False, "stopped_at": now}, synchronize_session=False)
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="LIVE_SESSION_EXPIRED",
            )

        row = LiveLocationTrack(
            id=str(uuid.uuid4()),
            session_id=request.session_id,
            user_id=user.id,
            latitude=request.lat,
            longitude=request.lon,
            accuracy_m=request.accuracy_m,
            speed_mps=request.speed_mps,
            heading_deg=request.heading_deg,
            recorded_at=recorded_at,
            expires_at=expires_at,
            is_active=True,
            created_at=now,
        )
        db.add(row)
        db.flush()

        rows = (
            db.query(LiveLocationTrack)
            .filter(
                LiveLocationTrack.session_id == request.session_id,
                LiveLocationTrack.user_id == user.id,
                LiveLocationTrack.is_active.is_(True),
            )
            .order_by(LiveLocationTrack.recorded_at.desc(), LiveLocationTrack.created_at.desc())
            .limit(50)
            .all()
        )
        point_count = (
            db.query(LiveLocationTrack)
            .filter(
                LiveLocationTrack.session_id == request.session_id,
                LiveLocationTrack.user_id == user.id,
            )
            .count()
        )
        ordered = list(reversed(rows))
        trail = [_row_to_point(r) for r in ordered]
        latest = trail[-1] if trail else _row_to_point(row)

    return LiveLocationSessionResponse(
        is_active=True,
        session_id=request.session_id,
        expires_at=expires_at.isoformat(),
        point_count=point_count,
        latest_point=latest,
        trail=trail,
    )


@router.post("/live/stop")
def stop_live_location_sharing(
    request: Optional[LiveLocationStopRequest] = None,
    user: UserProfile = Depends(get_current_user_from_header),
):
    """Stop the user's active live GPS sharing session(s) immediately."""
    from app.db.models import LiveLocationTrack
    from app.db.session import get_db_context

    now = datetime.now(timezone.utc)
    session_id = request.session_id if request else None

    with get_db_context() as db:
        query = db.query(LiveLocationTrack).filter(
            LiveLocationTrack.user_id == user.id,
            LiveLocationTrack.is_active.is_(True),
        )
        if session_id:
            query = query.filter(LiveLocationTrack.session_id == session_id)
        updated = query.update({"is_active": False, "stopped_at": now}, synchronize_session=False)

    return {
        "stopped": True,
        "stopped_points": updated,
        "stopped_at": now.isoformat(),
    }


@router.get("/live/current", response_model=LiveLocationSessionResponse)
def get_current_live_location_session(
    user: UserProfile = Depends(get_current_user_from_header),
):
    """Retrieve the user's active non-expired live location track, auto-expiring stale sessions."""
    from app.db.models import LiveLocationTrack
    from app.db.session import get_db_context

    now = datetime.now(timezone.utc)

    with get_db_context() as db:
        # Expire any sessions past their expiry window
        active_rows = (
            db.query(LiveLocationTrack)
            .filter(
                LiveLocationTrack.user_id == user.id,
                LiveLocationTrack.is_active.is_(True),
            )
            .order_by(LiveLocationTrack.created_at.desc())
            .all()
        )
        expired_ids = [r.id for r in active_rows if _as_utc(r.expires_at) <= now]
        if expired_ids:
            db.query(LiveLocationTrack).filter(LiveLocationTrack.id.in_(expired_ids)).update(
                {"is_active": False, "stopped_at": now},
                synchronize_session=False,
            )

        valid_rows = [r for r in active_rows if _as_utc(r.expires_at) > now]
        if not valid_rows:
            return LiveLocationSessionResponse(is_active=False)

        latest_session_id = valid_rows[0].session_id
        session_rows = [r for r in valid_rows if r.session_id == latest_session_id]
        session_rows.sort(key=lambda r: (_as_utc(r.recorded_at), _as_utc(r.created_at)))
        recent_rows = session_rows[-50:]
        trail = [_row_to_point(r) for r in recent_rows]
        expires_at = _as_utc(session_rows[-1].expires_at)

    return LiveLocationSessionResponse(
        is_active=True,
        session_id=latest_session_id,
        expires_at=expires_at.isoformat(),
        point_count=len(session_rows),
        latest_point=trail[-1] if trail else None,
        trail=trail,
    )
