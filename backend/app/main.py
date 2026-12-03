"""FastAPI Application for Matsya (powered by ORCA) with Multilingual Service."""
from datetime import date as dt_date, datetime, timezone, timedelta
import os
from pathlib import Path
import re
import threading
from typing import Any, Dict, List, Optional, cast
from dotenv import load_dotenv

# Load backend/.env explicitly
_env_file = Path(__file__).resolve().parent.parent / ".env"
if _env_file.exists():
    load_dotenv(dotenv_path=_env_file)
else:
    load_dotenv()
from fastapi import BackgroundTasks, FastAPI, Header, Query, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.agents.boundary_agent import check_marine_boundary_evidence
from app.agents.geospatial_agent import analyze_geospatial_context
from app.agents.hazard_agent import detect_proactive_hazards
from app.agents.intent_agent import parse_intent
from app.agents.ocean_analytics_agent import (
    analyze_chlorophyll_and_sst,
    analyze_productivity_decline,
    evaluate_zone_avoidance,
)
from app.agents.pfz_agent import get_pfz_zones_evidence
from app.agents.risk_agent import assess_risk
from app.agents.route_agent import plan_safe_marine_route
from app.agents.simulation_agent import run_what_if_simulation
from app.agents.weather_agent import get_marine_weather
from app.data.geofence import (
    GeofenceProvider,
    SpatialGeofenceProvider,
    evaluate_vessel_geofences,
)
from app.data.pfz.base import PFZProvider
from app.data.pfz.mock import IncoisPFZProvider
from app.data.weather.base import WeatherProvider
from app.data.weather.incois import IncoisWeatherProvider
from app.services.temporal import IST, resolve_query_time, TemporalResolution
from app.models.agent_models import (
    AgentResult,
    BoundaryEvidence,
    EcologyEvidence,
    EvidenceBundle,
    GeofenceZoneModel,
    HazardAlertEvidence,
    OceanAnalyticsEvidence,
    OperationalRecommendation,
    PFZEvidence,
    RiskEvidence,
    RouteEvidence,
    SimulationEvidence,
    TideInfo,
    WeatherEvidence,
    ZoneAvoidanceEvidence,
)
from app.routers.admin import router as admin_router
from app.routers.auth import router as auth_router, user_router
from app.routers.emergency import router as emergency_router
from app.routers.feedback import router as feedback_router
from app.routers.founder_email import router as founder_email_router
from app.routers.government import officer_router, router as government_router
from app.routers.location import router as location_router
from app.routers.marine_boundaries import router as marine_boundaries_router
from app.routers.notifications import router as notifications_router
from app.routers.pfz import router as pfz_router
from app.routers.voice import router as voice_router
from app.routers.chat import router as chat_router
from app.routers.auth import get_current_user_from_header, require_roles
from app.db.session import get_db
from app.db.models import Conversation, ChatRequestRecord
from app.models.user_models import UserProfile, UserRole, VALID_VESSEL_CLASSES
from app.core.brand import APP_NAME, ENGINE_FULL_NAME, ENGINE_NAME, TAGLINE
from app.services.chat_service import chat_storage_service
from app.services.marine_snapshot_service import marine_snapshot_service
from app.models.marine_snapshot import MarineSnapshot
from app.services.rate_limit import get_client_ip, rate_limiter
from app.services.tide_service import compute_lunar_tide_estimate, get_authoritative_tide
from app.services.trip_economics import calculate_trip_economics
from app.services.bhashini import BHASHINI_MODELS, SUPPORTED_LANGUAGES, bhashini_service
from app.services.dialogue_synthesizer import DialogueSynthesizer
from app.services.provider_health import ProviderUnavailable, snapshot
from app.services.planner import ExecutionPlan, Planner
from app.services.recommendation_engine import RecommendationReasoningEngine

# Initialize authoritative INCOIS data provider with low-bandwidth geospatial cache
from app.data.weather.combined import CombinedWeatherProvider

incois_provider = IncoisWeatherProvider()
weather_provider: WeatherProvider = CombinedWeatherProvider(incois_provider)
pfz_provider: PFZProvider = IncoisPFZProvider()
geofence_provider: GeofenceProvider = SpatialGeofenceProvider()

from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifecycle manager: ensures database schema exists, seeds baseline data, and runs periodic INCOIS ingestion."""
    import asyncio
    import logging
    import threading
    from app.services.ingestion.incois_ingestion_service import continuous_incois_ingestion_loop
    from app.services.founder_email import continuous_founder_email_loop
    from app.services.notifications.outbox import continuous_outbox_worker_loop
    from app.services.health_monitor import continuous_synthetic_login_loop
    logger = logging.getLogger("orca_lifespan")
    db_ready_event = threading.Event()

    def _background_init_and_seed():
        try:
            # Run alembic migrations unless build step already ran them (SKIP_RUNTIME_MIGRATIONS=true)
            skip_mig = os.getenv("SKIP_RUNTIME_MIGRATIONS", "false").strip().lower() in {"1", "true", "yes"}
            if not skip_mig:
                try:
                    from alembic.config import Config
                    from alembic import command
                    alembic_cfg = Config(os.path.join(os.path.dirname(os.path.dirname(__file__)), "alembic.ini"))
                    command.upgrade(alembic_cfg, "head")
                    logger.info("Alembic migrations applied successfully.")
                except Exception as mig_err:
                    logger.warning(f"Alembic migration note (falling back to create_all): {mig_err}")
                # Fallback: create any tables that may still be missing
                from app.db.session import init_db
                init_db()
            from seed.seed_database import seed_database
            seed_database(skip_init=True)
            logger.info("Database schema verification and seeding completed successfully.")
        except Exception as e:
            logger.warning(f"Database background init/seed note: {e}")
        finally:
            db_ready_event.set()

    # Launch background thread so uvicorn can bind to the port immediately without timing out
    init_thread = threading.Thread(target=_background_init_and_seed, daemon=True)
    init_thread.start()

    # Launch continuous background INCOIS ingestion, daily founder-email, and outbox tasks after DB init/seed finishes
    ingestion_task = asyncio.create_task(
        continuous_incois_ingestion_loop(provider=incois_provider, ready_event=db_ready_event)
    )
    founder_email_task = asyncio.create_task(
        continuous_founder_email_loop(ready_event=db_ready_event)
    )
    outbox_worker_task = asyncio.create_task(
        continuous_outbox_worker_loop(ready_event=db_ready_event)
    )
    synthetic_monitor_task = asyncio.create_task(
        continuous_synthetic_login_loop(ready_event=db_ready_event)
    )
    
    yield

    # Clean shutdown of background tasks
    synthetic_monitor_task.cancel()
    outbox_worker_task.cancel()
    founder_email_task.cancel()
    ingestion_task.cancel()
    for task in (synthetic_monitor_task, outbox_worker_task, founder_email_task, ingestion_task):
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title=f"{APP_NAME} API",
    description=f"{TAGLINE}. Coastal safety and marine decision-support API for India's coastal communities.",
    version="1.4.1",
    lifespan=lifespan,
)

@app.exception_handler(ProviderUnavailable)
async def unavailable_provider_handler(request, exc):
    status = 504 if exc.reason in {"TIMEOUT", "UPSTREAM_TIMEOUT"} else 502 if exc.reason in {"MALFORMED_REQUEST", "EVIDENCE_VALIDATION_FAILED", "EMPTY_RESPONSE"} else 503
    content = {"detail": "AI_PROVIDER_UNAVAILABLE", "reason": exc.reason, "upstream_status": exc.http_status}
    if getattr(exc, "request_id", None):
        content["request_id"] = exc.request_id
    return JSONResponse(status_code=status, content=content)

@app.exception_handler(Exception)
async def unhandled_exception_handler(request, exc):
    """Catch-all: ensures 500 errors return JSON with CORS headers and records error spikes (H3)."""
    import logging
    logging.getLogger("orca").error("Unhandled exception on %s %s: %s", request.method, request.url.path, exc, exc_info=True)
    try:
        from app.db.session import get_db_context
        from app.services.notifications.admin_alerts import record_server_error_and_check_spike

        with get_db_context() as db:
            record_server_error_and_check_spike(
                db,
                path=str(request.url.path),
                error_class=type(exc).__name__,
            )
    except Exception:
        pass
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})

def _today_ist_iso() -> str:
    return datetime.now(IST).date().isoformat()


def _as_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc) if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


_runtime_env = (os.getenv("APP_ENV") or os.getenv("ENVIRONMENT", "development")).lower()
frontend_origins = {
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGIN",
        "https://matsya.app,https://www.matsya.app,https://team-orbit-x-sih-26.vercel.app",
    ).split(",")
    if origin.strip()
}
frontend_origins.update([
    "https://matsya.app",
    "https://www.matsya.app",
    "https://team-orbit-x-sih-26.vercel.app",
    "https://team-orbitx-sih-26.vercel.app",
])
if _runtime_env not in {"production", "prod"}:
    frontend_origins.update([
        "http://localhost:5173",
        "http://localhost:5174",
        "http://localhost:5175",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
        "http://127.0.0.1:5175",
        "http://127.0.0.1:3000",
    ])
    _cors_origin_regex = r"^https://(www\.)?matsya\.app$|^https://team-orbit-?x-sih-26(-[a-z0-9-]+)?\.vercel\.app$|^http://(localhost|127\.0\.0\.1)(:\d+)?$"
else:
    _cors_origin_regex = r"^https://(www\.)?matsya\.app$|^https://team-orbit-?x-sih-26(-[a-z0-9-]+)?\.vercel\.app$"

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(frontend_origins),
    allow_origin_regex=_cors_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(GZipMiddleware, minimum_size=1000)

# Include API routers
app.include_router(pfz_router)
app.include_router(voice_router)
app.include_router(auth_router)
app.include_router(user_router)
app.include_router(marine_boundaries_router)
app.include_router(location_router)
app.include_router(government_router)
app.include_router(officer_router)
app.include_router(emergency_router)
app.include_router(feedback_router)
app.include_router(founder_email_router)
app.include_router(admin_router)
app.include_router(notifications_router)
app.include_router(chat_router)
from app.routers.intelligence import router as intelligence_router
app.include_router(intelligence_router)


@app.api_route("/health", methods=["GET", "HEAD"])
def health_check(
    strict: bool = Query(False, description="Require email provider to be configured and healthy"),
    live_email: Optional[bool] = Query(None, description="Force or skip live email provider probe"),
):
    """Deep health check for API, database (Neon/SQLite), and email provider (I1)."""
    from app.services.health_monitor import build_health_report

    code, payload = build_health_report(strict_email=strict, live_email=live_email)
    return JSONResponse(status_code=code, content=payload)


@app.post("/api/health/synthetic-check")
def trigger_synthetic_login_check(
    x_monitor_secret: Optional[str] = Header(None, alias="X-Monitor-Secret"),
    authorization: Optional[str] = Header(None),
):
    """Runs the synthetic test-account login check on demand (protected by X-Monitor-Secret or SUPER_ADMIN)."""
    import hmac
    from app.models.user_models import UserRole
    from app.routers.auth import get_optional_current_user
    from app.services.health_monitor import run_synthetic_login_check_inprocess

    configured_secret = os.getenv("SYNTHETIC_MONITOR_SECRET", "").strip()
    secret_ok = bool(
        configured_secret
        and x_monitor_secret
        and hmac.compare_digest(configured_secret, x_monitor_secret.strip())
    )
    if not secret_ok:
        user = get_optional_current_user(authorization)
        if not user:
            raise HTTPException(status_code=401, detail="Monitor authentication required")
        if user.role != UserRole.SUPER_ADMIN:
            raise HTTPException(status_code=403, detail="Super Admin access required")

    result = run_synthetic_login_check_inprocess()
    status_code = 200 if result.get("ok") else 503
    return JSONResponse(status_code=status_code, content=result)


@app.get("/api/health/providers")
def get_providers_health():
    """Returns non-secret public health and data provenance for all marine providers."""
    providers = [
        "incois",
        "incois_pfz",
        "open_meteo",
        "gemini",
        "isro_mosdac",
        "sarvam_stt",
        "sarvam_tts",
        "sarvam_translation",
        "bhashini_stt",
        "bhashini_tts",
        "bhashini_translation",
    ]
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "providers": {p: snapshot(p) for p in providers},
    }


def _validate_vessel_class(vessel_class: Optional[str]) -> Optional[str]:
    if vessel_class is None:
        return None
    cleaned = vessel_class.strip().lower()
    if not cleaned:
        return None
    if cleaned not in VALID_VESSEL_CLASSES:
        raise HTTPException(status_code=422, detail="UNSUPPORTED_VESSEL_CLASS")
    return cleaned


@app.get("/api/marine/snapshot", response_model=MarineSnapshot)
def get_snapshot(
    demo_scenario: Optional[str] = None,
    requested_time: Optional[str] = None,
    lat: Optional[float] = Query(None, ge=-90, le=90, allow_inf_nan=False),
    lon: Optional[float] = Query(None, ge=-180, le=180, allow_inf_nan=False),
    vessel_class: Optional[str] = Query(None),
    user: UserProfile = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    validated_vessel = _validate_vessel_class(vessel_class)
    effective_vessel = validated_vessel or (None if user.vessel_class in (None, "standard") else user.vessel_class)
    return marine_snapshot_service.resolve(
        db,
        user.id,
        weather_provider,
        requested_time,
        lat,
        lon,
        demo_scenario,
        vessel_class=effective_vessel,
    )


@app.get("/api/marine/demo-scenarios")
def get_demo_scenarios(user: UserProfile = Depends(get_current_user_from_header)):
    from app.services.demo_scenarios import SCENARIOS
    return SCENARIOS if os.getenv("DEMO_MODE", "false").lower() == "true" else {}


@app.get("/api/marine/snapshots/{snapshot_id}", response_model=MarineSnapshot)
def get_snapshot_by_id(snapshot_id: str, user: UserProfile = Depends(get_current_user_from_header), db: Session = Depends(get_db)):
    return marine_snapshot_service.get_by_id(db, user.id, snapshot_id)


@app.get("/api/marine/conditions")
def get_marine_conditions_endpoint(
    lat: float = Query(18.9220, ge=-90, le=90, allow_inf_nan=False),
    lon: float = Query(72.8347, ge=-180, le=180, allow_inf_nan=False),
    date: Optional[str] = Query(None),
    time_hint: Optional[str] = Query(None),
):
    temporal_res = resolve_query_time(text=time_hint or "", request_date=date)
    weather = get_marine_weather(
        provider=weather_provider,
        lat=lat,
        lon=lon,
        date=temporal_res.target_date,
        time_hint=temporal_res.time_hint,
        temporal_res=temporal_res,
    )
    return weather.model_dump()


@app.get("/api/marine/risk")
def get_marine_risk_endpoint(
    lat: float = Query(18.9220, ge=-90, le=90, allow_inf_nan=False),
    lon: float = Query(72.8347, ge=-180, le=180, allow_inf_nan=False),
    date: Optional[str] = Query(None),
    time_hint: Optional[str] = Query(None),
    vessel_class: Optional[str] = Query(None),
):
    validated_vessel = _validate_vessel_class(vessel_class)
    temporal_res = resolve_query_time(text=time_hint or "", request_date=date)
    weather = get_marine_weather(
        provider=weather_provider,
        lat=lat,
        lon=lon,
        date=temporal_res.target_date,
        time_hint=temporal_res.time_hint,
        temporal_res=temporal_res,
    )
    risk = assess_risk(weather, vessel_class=validated_vessel)
    res = risk.model_dump()
    if risk.profile:
        prof = risk.profile.model_dump()
        res["profile"] = prof
    return res


@app.get("/api/marine/forecast")
def get_marine_forecast_endpoint(
    lat: float = Query(18.9220, ge=-90, le=90, allow_inf_nan=False),
    lon: float = Query(72.8347, ge=-180, le=180, allow_inf_nan=False),
    date: Optional[str] = Query(None),
    time_hint: Optional[str] = Query(None),
):
    temporal_res = resolve_query_time(text=time_hint or "", request_date=date)
    weather = get_marine_weather(
        provider=weather_provider,
        lat=lat,
        lon=lon,
        date=temporal_res.target_date,
        time_hint=temporal_res.time_hint,
        temporal_res=temporal_res,
    )
    horizon = weather.forecast_horizon or []
    return {
        "location": {"lat": lat, "lon": lon},
        "forecast_horizon": horizon,
        "source": getattr(weather, "source", None),
        "issued_at": getattr(weather, "issued_at", None),
        "forecast_valid_at": getattr(weather, "forecast_valid_at", getattr(weather, "forecast_time", None)),
        "retrieved_at": getattr(weather, "retrieved_at", getattr(weather, "retrieval_time", None)),
        "target_period": getattr(weather, "target_period", None),
    }


class Location(BaseModel):
    lat: float = Field(..., ge=-90, le=90, allow_inf_nan=False, description="Latitude coordinate")
    lon: float = Field(..., ge=-180, le=180, allow_inf_nan=False, description="Longitude coordinate")


class QueryRequest(BaseModel):
    location: Location
    date: Optional[str] = Field(
        default_factory=_today_ist_iso,
        description="Date of forecast / inquiry (e.g. 'YYYY-MM-DD')",
    )
    question: str = Field(..., min_length=1, max_length=8000, description="User question or operational query")
    language: Optional[str] = Field(default="auto", max_length=16, description="Source language ('auto', 'gu', 'hi', 'en', etc.)")
    session_id: Optional[str] = Field(default=None, max_length=128, description="Optional session ID for multi-turn state")


class QueryResponse(BaseModel):
    answer: str
    reasoning: List[str]
    sources_used: List[str]
    plan: ExecutionPlan
    language: Optional[str] = Field(default="en", description="Detected or requested language code")
    language_name: Optional[str] = Field(default="English", description="Human readable language name")
    original_question: Optional[str] = Field(default=None, description="Original query prior to translation")
    english_question: Optional[str] = Field(default=None, description="English query processed by agents")
    risk_level: Optional[str] = Field(default=None, description="Evaluated safety risk level ('safe', 'caution', 'unsafe')")
    weather: Optional[WeatherEvidence] = Field(default=None, description="Structured meteorological evidence")
    nearest_pfz: Optional[List[PFZEvidence]] = Field(default=None, description="Structured PFZ evidence items")
    route: Optional[RouteEvidence] = Field(default=None, description="Recommended safe navigational route")
    geofences: Optional[List[GeofenceZoneModel]] = Field(default=None, description="Active maritime boundary evaluations")
    alerts: Optional[List[HazardAlertEvidence]] = Field(default=None, description="Active proactive hazard alerts")
    boundary: Optional[BoundaryEvidence] = Field(default=None, description="Marine Regions EEZ boundary evaluation")
    simulation: Optional[SimulationEvidence] = Field(default=None, description="What-if simulation results if requested")
    ocean_analytics: Optional[OceanAnalyticsEvidence] = Field(default=None, description="Ocean color and SST thermal front analytics")
    ecology: Optional[EcologyEvidence] = Field(default=None, description="Fish productivity decline ecological diagnostics")
    zone_avoidance: Optional[ZoneAvoidanceEvidence] = Field(default=None, description="Hazard and geofence zone avoidance evaluation")
    tide: Optional[TideInfo] = Field(default=None, description="Tidal height and timing predictions")
    recommendations: Optional[List[OperationalRecommendation]] = Field(default=None, description="Reliable operational recommendations with supporting evidence and reasoning")
    connectivity_mode: Optional[str] = Field(default="LIVE", description="Network mode ('LIVE', 'CACHED', 'DEGRADED', 'OFFLINE')")
    location: Optional[Dict[str, Any]] = Field(default=None, description="Vessel or resolved location coordinates")


class ChatHistoryItem(BaseModel):
    role: str = Field(..., description="'user' or 'assistant'")
    text: str = Field(..., description="Message text")


class ChatRequest(BaseModel):
    snapshot_id: Optional[str] = Field(default=None, max_length=64)
    requested_time: Optional[str] = None
    model_config = ConfigDict(extra="forbid")
    message: str = Field(..., min_length=1, max_length=8000, description="User message or question in any Indian language or English")
    location: Optional[Location] = Field(
        default=None,
        description="Vessel GPS location",
    )
    location_name: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Human-readable label for the user's currently selected coastal place",
    )
    date: Optional[str] = Field(
        default_factory=_today_ist_iso,
        description="Forecast date ('YYYY-MM-DD')",
    )
    language: Optional[str] = Field(
        default="auto",
        description="Language code ('auto', 'gu', 'hi', 'en', 'mr', 'ta', 'te', 'ml', 'bn', etc.)",
    )
    session_id: Optional[str] = Field(
        default=None,
        description="Unique session ID for multi-turn language persistence",
    )
    history: Optional[List[ChatHistoryItem]] = Field(
        default=None,
        description="Previous conversation turns for context-aware multi-turn reasoning",
    )
    request_id: Optional[str] = Field(default=None, max_length=128)


class ChatResponse(BaseModel):
    operational_trace: List[Dict[str, Any]] = Field(default_factory=list)
    ai_model: Optional[str] = None
    ai_fallback_used: bool = False
    snapshot_id: Optional[str] = None
    marine_snapshot: Optional[MarineSnapshot] = None
    language: str
    language_name: str
    original_message: str
    english_query: str
    answer: str
    reasoning: List[str]
    sources_used: List[str]
    plan: ExecutionPlan
    risk_level: Optional[str] = None
    weather: Optional[Dict[str, Any]] = None
    nearest_pfz: Optional[List[Dict[str, Any]]] = None
    route: Optional[Dict[str, Any]] = None
    geofences: Optional[List[Dict[str, Any]]] = None
    alerts: Optional[List[Dict[str, Any]]] = None
    boundary: Optional[Dict[str, Any]] = None
    simulation: Optional[Dict[str, Any]] = None
    ocean_analytics: Optional[Dict[str, Any]] = None
    ecology: Optional[Dict[str, Any]] = None
    zone_avoidance: Optional[Dict[str, Any]] = None
    tide: Optional[Dict[str, Any]] = None
    recommendations: Optional[List[Dict[str, Any]]] = None
    connectivity_mode: Optional[str] = "LIVE"
    location: Optional[Dict[str, Any]] = None
    switch_location: Optional[Dict[str, Any]] = None
    misuse_warning: Optional[Dict[str, Any]] = None
    session_id: Optional[str] = None
    request_id: Optional[str] = None
    intent: str = "general"
    mode: str = "live"
    agents_used: List[str] = Field(default_factory=list)
    data_timestamp: str
    fallback_used: bool = False
    original_transcript: Optional[str] = None
    detected_languages: Optional[List[str]] = None
    dominant_language: Optional[str] = None
    response_language: Optional[str] = None
    english_normalized_query: Optional[str] = None
    language_confidence: Optional[float] = None
    transcription_provider: Optional[str] = None




class SimulateRequest(BaseModel):
    location: Optional[Location] = Field(default_factory=lambda: Location(lat=18.9220, lon=72.8347))
    delta_wave_m: Optional[float] = Field(default=None, allow_inf_nan=False, description="Increase/decrease in wave height in metres")
    target_wave_m: Optional[float] = Field(default=None, allow_inf_nan=False, description="Absolute simulated wave height in metres")
    delta_wind_kmh: Optional[float] = Field(default=None, allow_inf_nan=False, description="Increase/decrease in wind speed in km/h")
    target_wind_kmh: Optional[float] = Field(default=None, allow_inf_nan=False, description="Absolute simulated wind speed in km/h")
    date: Optional[str] = Field(default_factory=_today_ist_iso)



class TranslateRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=8000, description="Text to translate")
    source_language: str = Field(..., min_length=2, max_length=16, description="Source ISO language code (e.g. 'gu', 'hi', 'en')")
    target_language: str = Field(..., min_length=2, max_length=16, description="Target ISO language code (e.g. 'en', 'gu', 'hi')")


class DetectLanguageRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=8000, description="Text to identify language for")


@app.api_route("/", methods=["GET", "HEAD"])
def root_status():
    return {
        "status": "healthy",
        "service": f"{APP_NAME} API",
        "product": APP_NAME,
        "engine": ENGINE_NAME,
        "version": app.version,
        "bhashini_configured": bhashini_service.is_configured,
        "sarvam_configured": bhashini_service.is_sarvam_configured,
        "capabilities": [
            "AI Marine Copilot",
            "Multi-Agent Execution",
            "INCOIS Wave/Wind Integration",
            "PFZ Intelligence & Bearing",
            "Safe Route Planning",
            "Geofence Proximity Warnings",
            "Proactive Hazard Alerts",
            "What-If Simulation",
            "Low-Bandwidth Geospatial Cache",
            "Bhashini Multilingual Support",
            "Sarvam Language Identification",
        ],
        "endpoints": [
            "/query",
            "/api/chat",
            "/api/simulate",
            "/api/route",
            "/api/alerts",
            "/api/geofences",
            "/api/demo/dahanu",
            "/api/languages",
            "/api/detect-language",
            "/api/translate",
            "/api/pfz",
            "/api/marine/conditions",
            "/api/marine/risk",
            "/api/marine/forecast",
            "/api/marine/tide",
            "/api/recommendations",
            "/api/analytics/ocean",
            "/api/analytics/productivity",
            "/api/analytics/zone-avoidance",
            "/api/emergency/contacts",
            "/api/emergency/sos",
        ],
    }


@app.get("/api/languages")
def get_supported_languages():
    """Returns the list of Indian regional languages supported by Matsya multilingual language service."""
    return {
        "languages": [
            {"code": code, "name": name}
            for code, name in SUPPORTED_LANGUAGES.items()
        ]
    }


@app.post("/api/detect-language")
def detect_language_endpoint(request: DetectLanguageRequest, req: Request):
    """Detects the Indian regional language and script of input text via Sarvam LID with deterministic fallback."""
    rate_limiter.check("detect_language", f"ip:{get_client_ip(req)}", limit=60, window_seconds=60)
    lid_res = bhashini_service.identify_language(request.text)
    return {
        "language": lid_res.short_code,
        "language_code": lid_res.language_code,
        "script_code": lid_res.script_code,
        "request_id": lid_res.request_id,
        "provider": lid_res.provider,
        "detection_status": lid_res.detection_status,
        "language_name": lid_res.language_name,
    }


@app.post("/api/translate")
def translate_endpoint(request: TranslateRequest, req: Request):
    """Translates text between Indian languages and English using Bhashini NMT."""
    rate_limiter.check("translate", f"ip:{get_client_ip(req)}", limit=60, window_seconds=60)
    translated = bhashini_service.translate(
        text=request.text,
        source_lang=request.source_language,
        target_lang=request.target_language,
    )
    return {
        "original_text": request.text,
        "translated_text": translated,
        "source_language": request.source_language,
        "target_language": request.target_language,
    }


class BhashiniTranslateRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=8000, description="Text to translate via Bhashini")
    source_language: str = Field(default="en", max_length=16, description="Source ISO language code (e.g. 'en', 'gu', 'hi')")
    target_language: str = Field(default="gu", max_length=16, description="Target ISO language code (e.g. 'gu', 'hi', 'en')")
    service_id: Optional[str] = Field(default=None, max_length=128, description="Optional custom Bhashini Service ID")


@app.get("/api/bhashini/status")
def bhashini_status_endpoint(_user: UserProfile = Depends(require_roles(UserRole.SUPER_ADMIN))):
    """Returns configuration status, credential checks, and supported Service IDs for Bhashini."""
    return {
        "is_configured": bhashini_service.is_configured,
        "has_user_id": bool(bhashini_service.user_id),
        "has_api_key": bool(bhashini_service.api_key),
        "has_inference_key": bool(bhashini_service.inference_api_key),
        "pipeline_id": bhashini_service.pipeline_id,
        "service_ids": BHASHINI_MODELS,
    }


@app.post("/api/bhashini/translate")
def bhashini_translate_endpoint(
    request: BhashiniTranslateRequest,
    _user: UserProfile = Depends(require_roles(UserRole.SUPER_ADMIN)),
):
    """
    Directly tests Bhashini translation (MeitY ULCA / Dhruva inference).
    Use this endpoint to verify live credentials and model responses.
    """
    if not bhashini_service.is_configured:
        raise HTTPException(
            status_code=400,
            detail="Bhashini credentials not configured. Please set BHASHINI_USER_ID, BHASHINI_API_KEY, and/or BHASHINI_INFERENCE_API_KEY in backend/.env",
        )
    translated = bhashini_service.translate_bhashini(
        text=request.text,
        source_lang=request.source_language,
        target_lang=request.target_language,
        service_id=request.service_id,
    )
    if translated is None:
        raise HTTPException(
            status_code=502,
            detail="Bhashini inference call failed. Verify network connectivity, API key validity, or serviceId.",
        )
    return {
        "status": "success",
        "provider": "bhashini",
        "original_text": request.text,
        "translated_text": translated,
        "source_language": request.source_language,
        "target_language": request.target_language,
        "service_id": request.service_id or BHASHINI_MODELS["translation"]["default"],
    }


@app.get("/api/geofences")
def get_geofences_endpoint(
    lat: float = Query(18.9220, ge=-90, le=90, allow_inf_nan=False),
    lon: float = Query(72.8347, ge=-180, le=180, allow_inf_nan=False),
):
    """Returns all registered maritime geofences and proximity alerts for coordinates."""
    geofences = evaluate_vessel_geofences(lat, lon)
    active_alerts = [g.model_dump() for g in geofences if g.is_proximity_warning or g.is_inside]
    return {
        "vessel_location": {"lat": lat, "lon": lon},
        "vessel_lat": lat,
        "vessel_lon": lon,
        "geofences": [g.model_dump() for g in geofences],
        "status": {
            "active_alerts": active_alerts,
            "is_inside_restricted_zone": any(g.is_inside for g in geofences),
        },
    }


@app.get("/api/alerts")
def get_hazard_alerts_endpoint(
    lat: float = Query(18.9220, ge=-90, le=90, allow_inf_nan=False),
    lon: float = Query(72.8347, ge=-180, le=180, allow_inf_nan=False),
    date: Optional[str] = None,
):
    """Returns active proactive hazard alerts for given coordinates."""
    q_date = date or _today_ist_iso()
    weather = get_marine_weather(provider=weather_provider, lat=lat, lon=lon, date=q_date)
    alerts = detect_proactive_hazards(lat=lat, lon=lon, weather=weather)
    return {
        "location": {"lat": lat, "lon": lon},
        "date": q_date,
        "active_alerts_count": len(alerts),
        "alerts": [a.model_dump() for a in alerts],
    }


@app.post("/api/simulate")
def simulate_endpoint(request: SimulateRequest):
    """Performs a direct what-if counterfactual scenario simulation."""
    if request.location is None:
        raise HTTPException(
            status_code=422,
            detail="Location is required for marine intelligence queries. Enable location access or choose a port.",
        )
    lat = request.location.lat
    lon = request.location.lon
    q_date = request.date or _today_ist_iso()

    weather = get_marine_weather(provider=weather_provider, lat=lat, lon=lon, date=q_date)
    risk = assess_risk(weather)
    if weather.wave_height_m is None or weather.wind_speed_kmh is None or weather.cache_status not in {"fresh", "live", "cached"}:
        raise HTTPException(status_code=503, detail="Current baseline measurements unavailable")

    sim = run_what_if_simulation(
        baseline_weather=weather,
        baseline_risk=risk,
        delta_wave_m=request.delta_wave_m,
        target_wave_m=request.target_wave_m,
        delta_wind_kmh=request.delta_wind_kmh,
        target_wind_kmh=request.target_wind_kmh,
    )
    return {
        "baseline_weather": weather.model_dump(),
        "baseline_risk": risk.model_dump(),
        "simulation": sim.model_dump(),
    }


@app.post("/api/demo/dahanu")
def run_dahanu_killer_demo(req: Request, language: str = "en"):
    """
    SIH Guided Demo Endpoint:
    'Fisherman near Dahanu wants to find the nearest PFZ, determine whether tomorrow morning
    is safe for fishing, and receive a safe navigational route.'
    """
    rate_limiter.check("demo_dahanu", f"ip:{get_client_ip(req)}", limit=30, window_seconds=60)
    question = "I am near Dahanu. Find the nearest PFZ, tell me whether it is safe to go tomorrow morning, and suggest the safest route."
    res = _process_orca_query(
        question_raw=question,
        lat=19.9700,
        lon=72.7300,
        query_date=_today_ist_iso(),
        requested_lang=language,
    )
    return res



def _process_orca_query(
    question_raw: str,
    lat: float,
    lon: float,
    query_date: str,
    requested_lang: str = "auto",
    session_id: Optional[str] = None,
    history: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """
    Core ORCA Agentic Multilingual Pipeline:
    1. Language Detection via Bhashini
    2. Translation: User Indic Language -> English
    3. Multi-Agent Reasoning (Intent -> Planner -> Weather -> Risk -> PFZ -> Route)
    4. Translation: English Synthesized Answer -> User Indic Language
    """
    reasoning: List[str] = []
    sources_used: List[str] = []
    agent_results: List[AgentResult] = []

    # Step 1: Detect or resolve language using Segment-Aware Multilingual Policy
    decision = bhashini_service.determine_query_language(
        text=question_raw,
        requested_lang=requested_lang,
        session_id=session_id,
        user_profile_lang=None,
        transcription_provider="typed",
    )
    detected_lang = decision.response_language
    lang_name = SUPPORTED_LANGUAGES.get(detected_lang, detected_lang.upper())
    english_question = decision.english_normalized_query

    sources_used.append("bhashini_multilingual_service")
    sources_used.append("sarvam_ai_language_service")

    reasoning.append(
        f"Language Layer (Multilingual Policy): Determined response language '{lang_name}' ({detected_lang}) [confidence: {decision.language_confidence:.2f}, detected: {', '.join(decision.detected_languages)}]."
    )
    if detected_lang != "en":
        reasoning.append(
            f"Bhashini Multilingual Layer: Normalized user query to English: '{english_question}'."
        )
    else:
        reasoning.append(
            f"Bhashini Multilingual Layer: Processed query: '{english_question}'."
        )

    # Step 3: Intent Classification & Entity Extraction (with multi-turn context resolution)
    intent_res = parse_intent(english_question, history=history)
    sources_used.append("intent_agent")
    detected_intent = intent_res.get("intent", "general")
    location_hint = intent_res.get("location_hint")
    resolved_coords = intent_res.get("resolved_coords")
    time_hint = intent_res.get("time_hint")
    temporal_res = resolve_query_time(text=english_question, request_date=query_date)
    time_hint = temporal_res.time_hint or time_hint
    active_date = temporal_res.target_date
    sim_delta_wave = intent_res.get("simulation_delta_wave")
    sim_delta_wind = intent_res.get("simulation_delta_wind")
    sim_target_wave = intent_res.get("simulation_target_wave")
    sim_target_wind = intent_res.get("simulation_target_wind")

    active_lat = lat
    active_lon = lon
    if resolved_coords and ((abs(lat - 18.9220) < 0.001 and abs(lon - 72.8347) < 0.001) or "near" in english_question.lower()):
        active_lat = resolved_coords["lat"]
        active_lon = resolved_coords["lon"]
        reasoning.append(
            f"Geospatial Entity Resolution: Resolved location entity '{location_hint}' to coordinates ({active_lat:.4f}°N, {active_lon:.4f}°E)."
        )
    elif not location_hint:
        try:
            from app.services.location.coastal_distance import coastal_distance_service
            c_info = coastal_distance_service.calculate_coastal_distance(active_lat, active_lon)
            if c_info and c_info.get("nearest_coastal_point"):
                np_name = c_info["nearest_coastal_point"]["name"]
                c_reg = c_info.get("coastal_region")
                location_hint = f"{np_name} Coast, {c_reg}" if c_reg and c_reg not in np_name else np_name
                reasoning.append(
                    f"Coastal Georeferencing: Station at ({active_lat:.4f}°N, {active_lon:.4f}°E) georeferenced to {location_hint}."
                )
        except Exception:
            pass

    agent_results.append(
        AgentResult(
            agent="intent_agent",
            action="parse_intent",
            success=True,
            evidence=intent_res,
        )
    )

    reasoning_desc = f"Detected intent '{detected_intent}'"
    if location_hint:
        reasoning_desc += f" (station: '{location_hint}')"
    if time_hint:
        reasoning_desc += f" (timeframe: '{temporal_res.description}')"
    reasoning.append(f"{reasoning_desc} for query: '{english_question}'.")

    # Step 4: Deterministic Task Planning
    plan = Planner.plan(
        question=english_question,
        intent=detected_intent,
        lat=active_lat,
        lon=active_lon,
        date=active_date,
    )
    sources_used.append("planner")
    agent_results.append(
        AgentResult(
            agent="planner",
            action="generate_plan",
            success=True,
            evidence={"task_count": len(plan.tasks), "intent": plan.intent},
        )
    )

    task_signatures = [f"{t.agent}:{t.action}" for t in plan.tasks]
    if task_signatures:
        reasoning.append(
            f"Generated execution plan with {len(plan.tasks)} task(s): {', '.join(task_signatures)}."
        )
    else:
        reasoning.append(
            f"Generated execution plan (0 tasks): no operational retrieval tasks required for '{detected_intent}' intent."
        )

    needs_weather = any(t.agent == "weather_agent" for t in plan.tasks) or detected_intent in ["weather_conditions", "safety_check", "chlorophyll_sst_analytics", "zone_avoidance"]
    needs_risk = any(t.agent == "risk_agent" for t in plan.tasks)
    needs_pfz = any(t.agent == "pfz_agent" for t in plan.tasks) or detected_intent in ["nearest_pfz", "chlorophyll_sst_analytics", "zone_avoidance"]
    needs_geospatial = any(t.agent == "geospatial_agent" for t in plan.tasks)
    needs_route = any(t.agent == "route_agent" for t in plan.tasks)
    needs_hazard = any(t.agent == "hazard_agent" for t in plan.tasks) or detected_intent in ["hazard_alerts", "zone_avoidance"]
    needs_boundary = any(t.agent == "boundary_agent" for t in plan.tasks) or detected_intent == "marine_boundary" or any(k in english_question.lower() for k in ["eez", "exclusive economic zone", "maritime boundary", "territorial water", "international water"])
    needs_sim = any(t.agent == "simulation_agent" for t in plan.tasks)
    needs_ocean_analytics = any(t.agent == "ocean_analytics_agent" and t.action == "analyze_chlorophyll_sst" for t in plan.tasks) or detected_intent == "chlorophyll_sst_analytics"
    needs_ecology = any(t.agent == "ocean_analytics_agent" and t.action == "analyze_productivity_decline" for t in plan.tasks) or detected_intent == "fish_productivity_decline"
    needs_zone_avoidance = any(t.agent == "ocean_analytics_agent" and t.action == "evaluate_zone_avoidance" for t in plan.tasks) or detected_intent == "zone_avoidance"

    weather_evidence: Optional[WeatherEvidence] = None
    risk_evidence: Optional[RiskEvidence] = None
    pfz_evidence_list: List[PFZEvidence] = []
    route_evidence: Optional[RouteEvidence] = None
    geofence_list: List[GeofenceZoneModel] = []
    alert_list: List[HazardAlertEvidence] = []
    boundary_evidence: Optional[BoundaryEvidence] = None
    simulation_evidence: Optional[SimulationEvidence] = None
    ocean_analytics_evidence: Optional[OceanAnalyticsEvidence] = None
    ecology_evidence: Optional[EcologyEvidence] = None
    zone_avoidance_evidence: Optional[ZoneAvoidanceEvidence] = None
    tide_evidence: Optional[TideInfo] = None
    executed_tasks: List[str] = []

    # Step 5: Multi-agent execution
    # 5a. Weather Agent
    if needs_weather or needs_risk or needs_ocean_analytics or needs_zone_avoidance:
        weather_evidence = get_marine_weather(
            provider=weather_provider,
            lat=active_lat,
            lon=active_lon,
            date=active_date,
            time_hint=time_hint,
            temporal_res=temporal_res,
        )
        sources_used.append(weather_evidence.source)
        executed_tasks.append("weather_agent:get_marine_conditions")
        agent_results.append(
            AgentResult(
                agent="weather_agent",
                action="get_marine_conditions",
                success=True,
                evidence=weather_evidence.model_dump(),
            )
        )
        c_stat = weather_evidence.cache_status or "unavailable"
        reasoning.append(
            f"Evidence (weather_agent): source='{weather_evidence.source}' ({c_stat}), target_period='{temporal_res.description}', forecast_valid_at={weather_evidence.forecast_valid_at or 'UNAVAILABLE'}, issued_at={weather_evidence.issued_at or 'N/A'}, retrieved_at={weather_evidence.retrieved_at or 'N/A'}, forecast='{weather_evidence.forecast}', wave_height={weather_evidence.wave_height_m}m, wind_speed={weather_evidence.wind_speed_kmh} km/h."
        )

        # Tide data is deliberately omitted until a timestamped authoritative provider is configured.

    # 5b. Risk Assessment Agent
    if needs_risk:
        if weather_evidence is None:
            weather_evidence = get_marine_weather(
                provider=weather_provider,
                lat=active_lat,
                lon=active_lon,
                date=active_date,
                time_hint=time_hint,
                temporal_res=temporal_res,
            )
            sources_used.append(weather_evidence.source)
        risk_evidence = assess_risk(weather_evidence)
        sources_used.append(risk_evidence.source)
        executed_tasks.append("risk_agent:assess_risk")
        agent_results.append(
            AgentResult(
                agent="risk_agent",
                action="assess_risk",
                success=True,
                evidence=risk_evidence.model_dump(),
            )
        )
        reasoning.append(
            f"Evidence (risk_agent): assessed safety risk as '{risk_evidence.level.upper()}' ({risk_evidence.safety_label}) -> {risk_evidence.reason}."
        )

    # 5c. PFZ & Geospatial Agents
    if needs_pfz or needs_ocean_analytics or needs_zone_avoidance:
        wave_h = weather_evidence.wave_height_m if weather_evidence else None
        pfz_evidence_list = get_pfz_zones_evidence(
            provider=pfz_provider,
            lat=active_lat,
            lon=active_lon,
            wave_height_m=wave_h,
        )
        sources_used.append(pfz_evidence_list[0].source if pfz_evidence_list else "pfz_unavailable")
        executed_tasks.append("pfz_agent:find_nearest_zones")
        agent_results.append(
            AgentResult(
                agent="pfz_agent",
                action="find_nearest_zones",
                success=True,
                evidence={"count": len(pfz_evidence_list)},
            )
        )

        nearest_desc_items = []
        for z in pfz_evidence_list[:2]:
            b_str = f", bearing {int(z.bearing_deg)}°" if z.bearing_deg is not None else ""
            nearest_desc_items.append(f"{z.name} ({z.distance_km} km away{b_str}, {', '.join(z.species[:2])})")
        reasoning.append(
            f"Evidence (pfz_agent): identified {len(pfz_evidence_list)} INCOIS Potential Fishing Zones. Nearest: {'; '.join(nearest_desc_items)}."
        )

    if needs_geospatial or needs_zone_avoidance or needs_boundary:
        sources_used.append("geospatial_agent")
        executed_tasks.append("geospatial_agent:calculate_distance")
        geo_context = analyze_geospatial_context(
            vessel_lat=active_lat,
            vessel_lon=active_lon,
            target_lat=pfz_evidence_list[0].latitude if pfz_evidence_list else None,
            target_lon=pfz_evidence_list[0].longitude if pfz_evidence_list else None,
        )
        geofence_list = evaluate_vessel_geofences(active_lat, active_lon)
        agent_results.append(
            AgentResult(
                agent="geospatial_agent",
                action="calculate_distance",
                success=True,
                evidence={"geofence_count": len(geofence_list)},
            )
        )
        if pfz_evidence_list:
            reasoning.append(
                f"Evidence (geospatial_agent): calculated Great Circle distance={pfz_evidence_list[0].distance_km} km, bearing={geo_context.get('target_bearing_deg', 'N/A')}° ({geo_context.get('target_bearing_cardinal', '')})."
            )

    # 5d. Route Agent
    if needs_route and pfz_evidence_list and weather_evidence and weather_evidence.wave_height_m is not None and weather_evidence.wind_speed_kmh is not None and weather_evidence.cache_status in {"fresh", "live", "cached"}:
        target_pfz = pfz_evidence_list[0]
        route_evidence = plan_safe_marine_route(
            origin_lat=active_lat,
            origin_lon=active_lon,
            dest_lat=target_pfz.latitude,
            dest_lon=target_pfz.longitude,
            dest_name=target_pfz.name,
            origin_name=location_hint or f"Station ({active_lat:.2f}N, {active_lon:.2f}E)",
            weather=weather_evidence,
        )
        sources_used.append("route_optimizer_agent")
        executed_tasks.append("route_agent:plan_safe_route")
        agent_results.append(
            AgentResult(
                agent="route_agent",
                action="plan_safe_route",
                success=True,
                evidence=route_evidence.model_dump(),
            )
        )
        avoided = f" (avoided: {', '.join(route_evidence.avoided_zones)})" if route_evidence.avoided_zones else ""
        reasoning.append(
            f"Evidence (route_agent): computed safe navigation corridor to {target_pfz.name} -> {route_evidence.distance_km} km ({route_evidence.distance_nm} NM, ~{route_evidence.estimated_duration_hours}h at 8 knots){avoided}."
        )

    # 5e. Hazard Alert Agent
    if needs_hazard or needs_zone_avoidance:
        alert_list = detect_proactive_hazards(
            lat=active_lat,
            lon=active_lon,
            weather=weather_evidence,
            location_name=location_hint or f"Sector ({active_lat:.2f}N, {active_lon:.2f}E)",
        )
        sources_used.append("orca_hazard_heuristic")
        executed_tasks.append("hazard_agent:detect_hazards")
        agent_results.append(
            AgentResult(
                agent="hazard_agent",
                action="detect_hazards",
                success=True,
                evidence={"alert_count": len(alert_list)},
            )
        )
        if alert_list:
            alert_titles = [f"[{a.severity.upper()}] {a.title}" for a in alert_list[:2]]
            reasoning.append(
                f"Evidence (hazard_agent): detected {len(alert_list)} active hazard alert(s): {'; '.join(alert_titles)}."
            )
        else:
            reasoning.append("Evidence (hazard_agent): no threshold alerts produced from available inputs; coverage may be incomplete.")

    # 5f. Simulation Agent
    if needs_sim and weather_evidence and risk_evidence and weather_evidence.wave_height_m is not None and weather_evidence.wind_speed_kmh is not None and weather_evidence.cache_status in {"fresh", "live", "cached"}:
        has_sim_param = any(
            v is not None for v in (sim_delta_wave, sim_target_wave, sim_delta_wind, sim_target_wind)
        )
        simulation_evidence = run_what_if_simulation(
            baseline_weather=weather_evidence,
            baseline_risk=risk_evidence,
            delta_wave_m=sim_delta_wave if has_sim_param else 1.0,
            target_wave_m=sim_target_wave,
            delta_wind_kmh=sim_delta_wind,
            target_wind_kmh=sim_target_wind,
        )
        sources_used.append("what_if_simulation_agent")
        executed_tasks.append("simulation_agent:run_simulation")
        agent_results.append(
            AgentResult(
                agent="simulation_agent",
                action="run_simulation",
                success=True,
                evidence=simulation_evidence.model_dump(),
            )
        )
        reasoning.append(
            f"Evidence (simulation_agent): evaluated counterfactual scenario ({simulation_evidence.parameter_modified}: {simulation_evidence.baseline_value} -> {simulation_evidence.simulated_value}). Impact: {simulation_evidence.impact_summary}."
        )

    # 5g. Boundary Agent (Marine Regions EEZ)
    if needs_boundary:
        boundary_evidence = check_marine_boundary_evidence(lat=active_lat, lon=active_lon)
        sources_used.append(boundary_evidence.source)
        executed_tasks.append("boundary_agent:check_marine_boundary")
        agent_results.append(
            AgentResult(
                agent="boundary_agent",
                action="check_marine_boundary",
                success=True,
                evidence=boundary_evidence.model_dump(),
            )
        )
        reasoning.append(
            f"Evidence (boundary_agent): {boundary_evidence.status_message} (source: {boundary_evidence.source}, {boundary_evidence.dataset_version})."
        )

    # 5h. Ocean Analytics Agent (Chlorophyll & SST)
    if needs_ocean_analytics or needs_ecology:
        reasoning.append("Satellite ocean colour and historical catch observations are unavailable; no measured trend can be reported.")

    if needs_zone_avoidance:
        zone_avoidance_evidence = evaluate_zone_avoidance(
            lat=active_lat,
            lon=active_lon,
            weather=weather_evidence,
            geofences=geofence_list,
            candidate_pfz=pfz_evidence_list,
        )
        sources_used.append(zone_avoidance_evidence.source)
        executed_tasks.append("ocean_analytics_agent:evaluate_zone_avoidance")
        agent_results.append(
            AgentResult(
                agent="ocean_analytics_agent",
                action="evaluate_zone_avoidance",
                success=True,
                evidence=zone_avoidance_evidence.model_dump(),
            )
        )
        reasoning.append(
            f"Evidence (ocean_analytics_agent): classified {len(zone_avoidance_evidence.avoided_zones)} zone(s) to avoid ({zone_avoidance_evidence.overall_avoidance_status}) with {len(zone_avoidance_evidence.safe_alternative_zones)} safe alternative grounds."
        )

    # Data freshness is separate from whether an AI/network request succeeded.
    _cache_status = (
        weather_evidence.cache_status
        if weather_evidence and not weather_evidence.is_mock and weather_evidence.cache_status
        else ""
    )
    connectivity_mode = {"fresh": "FRESH", "live": "FRESH", "cached": "CACHED", "stale": "STALE"}.get(
        _cache_status, "UNAVAILABLE"
    )

    # Construct EvidenceBundle
    safe_date = query_date or active_date or _today_ist_iso()
    evidence_bundle = EvidenceBundle(
        weather=weather_evidence,
        pfz_zones=pfz_evidence_list,
        risk=risk_evidence,
        route=route_evidence,
        geofences=geofence_list,
        alerts=alert_list,
        boundary=boundary_evidence,
        simulation=simulation_evidence,
        ocean_analytics=ocean_analytics_evidence,
        ecology=ecology_evidence,
        zone_avoidance=zone_avoidance_evidence,
        tide=tide_evidence,
        location_lat=active_lat,
        location_lon=active_lon,
        date=safe_date,
        connectivity_mode=connectivity_mode,
    )

    # Generate Reliable Operational Recommendations with Supporting Evidence & Reasoning Derivation
    recommendations = RecommendationReasoningEngine.generate_recommendations(
        bundle=evidence_bundle,
        user_question=english_question,
        intent=detected_intent,
    )
    evidence_bundle.recommendations = recommendations
    if recommendations:
        reasoning.append(
            f"Reliable Recommendation Engine: Generated {len(recommendations)} evidence-backed recommendation(s) with transparent reasoning traces."
        )

    if executed_tasks:
        reasoning.append(f"Executed agent tasks: {', '.join(executed_tasks)}.")

    # Step 6: Dynamic Conversational & Operational Response Synthesis
    loc_title = f"{location_hint} ({active_lat:.4f}°N, {active_lon:.4f}°E)" if location_hint else f"Station ({active_lat:.4f}°N, {active_lon:.4f}°E)"

    synthesized_answer = DialogueSynthesizer.synthesize_response(
        user_query=question_raw,
        english_query=english_question,
        detected_intent=detected_intent,
        evidence=evidence_bundle,
        location_title=loc_title,
        target_lang=detected_lang,
        history=history,
    )
    reasoning.append("Response generated by Gemini from the supplied evidence and conversation history.")
    localized_reasoning = reasoning
    final_answer = synthesized_answer

    return {
        "language": detected_lang,
        "language_name": lang_name,
        "original_message": question_raw,
        "english_query": english_question,
        "answer": final_answer,
        "reasoning": localized_reasoning,
        "sources_used": sources_used,
        "plan": plan,
        "risk_level": risk_evidence.level if risk_evidence else None,
        "weather": weather_evidence.model_dump() if weather_evidence else None,
        "nearest_pfz": [z.model_dump() for z in pfz_evidence_list] if pfz_evidence_list else None,
        "route": route_evidence.model_dump() if route_evidence else None,
        "geofences": [g.model_dump() for g in geofence_list] if geofence_list else None,
        "alerts": [a.model_dump() for a in alert_list] if alert_list else None,
        "boundary": boundary_evidence.model_dump() if boundary_evidence else None,
        "simulation": simulation_evidence.model_dump() if simulation_evidence else None,
        "ocean_analytics": ocean_analytics_evidence.model_dump() if ocean_analytics_evidence else None,
        "ecology": ecology_evidence.model_dump() if ecology_evidence else None,
        "zone_avoidance": zone_avoidance_evidence.model_dump() if zone_avoidance_evidence else None,
        "tide": tide_evidence.model_dump() if tide_evidence else None,
        "recommendations": [r.model_dump() for r in recommendations],
        "connectivity_mode": connectivity_mode,
        "location": {"lat": active_lat, "lon": active_lon, "name": location_hint},
        "intent": detected_intent,
        "agents_used": list(dict.fromkeys(task.split(":", 1)[0] for task in executed_tasks)),
        "data_timestamp": (weather_evidence.retrieval_time if weather_evidence and weather_evidence.retrieval_time else datetime.now(timezone.utc).isoformat()),
        "fallback_used": connectivity_mode != "FRESH",
        "original_transcript": decision.original_transcript,
        "detected_languages": decision.detected_languages,
        "dominant_language": decision.dominant_language,
        "response_language": decision.response_language,
        "english_normalized_query": decision.english_normalized_query,
        "language_confidence": decision.language_confidence,
        "transcription_provider": decision.transcription_provider,
    }


@app.post("/query", response_model=QueryResponse)
def handle_query(request: QueryRequest, req: Request) -> QueryResponse:
    """Multilingual query endpoint for Matsya (powered by ORCA)."""
    rate_limiter.check("query", f"ip:{get_client_ip(req)}", limit=30, window_seconds=60)
    result = _process_orca_query(
        question_raw=request.question,
        lat=request.location.lat,
        lon=request.location.lon,
        query_date=request.date or _today_ist_iso(),
        requested_lang=request.language or "auto",
        session_id=request.session_id,
    )
    return QueryResponse(
        answer=result["answer"],
        reasoning=result["reasoning"],
        sources_used=result["sources_used"],
        plan=result["plan"],
        language=result["language"],
        language_name=result["language_name"],
        original_question=result["original_message"],
        english_question=result["english_query"],
        risk_level=result.get("risk_level"),
        weather=result.get("weather"),
        nearest_pfz=result.get("nearest_pfz"),
        route=result.get("route"),
        geofences=result.get("geofences"),
        alerts=result.get("alerts"),
        boundary=result.get("boundary"),
        simulation=result.get("simulation"),
        ocean_analytics=result.get("ocean_analytics"),
        ecology=result.get("ecology"),
        zone_avoidance=result.get("zone_avoidance"),
        tide=result.get("tide"),
        recommendations=result.get("recommendations"),
        connectivity_mode=result.get("connectivity_mode", "LIVE"),
        location=result.get("location"),
    )


def generate_operational_fallback(question: str, lang: str, loc_title: str) -> str:
    raise ProviderUnavailable("LEGACY_SYNTHETIC_TEMPLATE_DISABLED")


@app.post("/api/chat", response_model=ChatResponse)
def handle_chat(
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    user: UserProfile = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
) -> ChatResponse:
    """Dedicated conversational endpoint with Bhashini multilingual orchestration."""
    rate_limiter.check("chat", user.id, limit=30)
    from app.services.snapshot_chat import process_snapshot_chat
    # Client coordinates do not override the authenticated saved location.
    from app.services.marine_snapshot_service import digest
    from sqlalchemy.exc import IntegrityError

    effective_date = request.date or _today_ist_iso()
    record_id = (
        digest([user.id, request.session_id, request.request_id])
        if request.request_id and request.session_id
        else digest([user.id, request.request_id])
        if request.request_id
        else None
    )
    payload_hash = digest([request.message, request.language, request.requested_time, request.snapshot_id, effective_date])
    request_record = db.get(ChatRequestRecord, record_id) if record_id else None
    session_id: Optional[str] = request.session_id
    if request_record and not session_id:
        session_id = str(request_record.conversation_id)

    if not session_id:
        conversation = chat_storage_service.create(db, user.id, request.message[:80])
        db.commit()
        session_id = str(conversation.id)

    request.session_id = session_id

    history_dicts = chat_storage_service.context(
        db,
        user.id,
        session_id,
        exclude_request_id=request.request_id if request_record is not None else None,
    )
    if history_dicts is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    append_user = request_record is None
    claim_time = datetime.now(timezone.utc)
    if request_record:
        if request_record.payload_hash != payload_hash:
            raise HTTPException(status_code=409, detail="CHAT_REQUEST_ID_REUSED")
        if request_record.status == "completed" and request_record.response_json is not None:
            return ChatResponse.model_validate_json(str(request_record.response_json))
        previous_claim = cast(datetime, request_record.updated_at)
        if request_record.status == "processing" and _as_utc(previous_claim) > claim_time - timedelta(minutes=10):
            raise HTTPException(status_code=409, detail="CHAT_REQUEST_IN_PROGRESS")
        # Expired worker leases and failed attempts reuse the persisted user turn.
        changed = db.query(ChatRequestRecord).filter_by(id=record_id, status=request_record.status, updated_at=previous_claim).update({"status":"processing", "updated_at":claim_time})
        if changed != 1:
            db.rollback()
            raise HTTPException(status_code=409, detail="CHAT_REQUEST_IN_PROGRESS")
    elif record_id:
        request_record = ChatRequestRecord(id=record_id, user_id=user.id, conversation_id=session_id,
            payload_hash=payload_hash, status="processing", updated_at=claim_time)
        db.add(request_record)
    if append_user:
        chat_storage_service.append(db, user.id, session_id, "user", request.message, request.language or "auto", {"request_id":request.request_id,"requested_time":request.requested_time,"request_language":request.language})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="CHAT_REQUEST_IN_PROGRESS")
    try:
        from app.services.provider_health import provider_request
        with provider_request(request.request_id):
            result = process_snapshot_chat(
                request,
                user,
                db,
                weather_provider,
                history_dicts,
                background_tasks=background_tasks,
            )
    except Exception:
        db.rollback()
        if record_id:
            db.query(ChatRequestRecord).filter_by(id=record_id, status="processing", updated_at=claim_time).update({"status":"failed", "updated_at":datetime.now(timezone.utc)})
            db.commit()
        raise

    response = ChatResponse(
        operational_trace=result.get("operational_trace", []),
        ai_model=result.get("ai_model"), ai_fallback_used=result.get("ai_fallback_used", False),
        snapshot_id=result.get("snapshot_id"), marine_snapshot=result.get("marine_snapshot"),
        language=result["language"],
        language_name=result["language_name"],
        original_message=result["original_message"],
        english_query=result["english_query"],
        answer=result["answer"],
        reasoning=result["reasoning"],
        sources_used=result["sources_used"],
        plan=result["plan"],
        risk_level=result.get("risk_level"),
        weather=result.get("weather"),
        nearest_pfz=result.get("nearest_pfz"),
        route=result.get("route"),
        geofences=result.get("geofences"),
        alerts=result.get("alerts"),
        boundary=result.get("boundary"),
        simulation=result.get("simulation"),
        ocean_analytics=result.get("ocean_analytics"),
        ecology=result.get("ecology"),
        zone_avoidance=result.get("zone_avoidance"),
        tide=result.get("tide"),
        recommendations=result.get("recommendations"),
        connectivity_mode=result.get("connectivity_mode", "LIVE"),
        location=result.get("location"),
        switch_location=result.get("switch_location"),
        misuse_warning=result.get("misuse_warning"),
        session_id=request.session_id,
        request_id=request.request_id,
        intent=result.get("intent", "general"),
        mode=result.get("connectivity_mode", "LIVE").lower(),
        agents_used=result.get("agents_used", []),
        data_timestamp=result.get("data_timestamp") or datetime.now(timezone.utc).isoformat(),
        fallback_used=result.get("fallback_used", False),
        original_transcript=result.get("original_transcript"),
        detected_languages=result.get("detected_languages"),
        dominant_language=result.get("dominant_language"),
        response_language=result.get("response_language"),
        english_normalized_query=result.get("english_normalized_query"),
        language_confidence=result.get("language_confidence"),
        transcription_provider=result.get("transcription_provider"),
    )
    if record_id:
        claimed = db.query(ChatRequestRecord).filter_by(id=record_id, status="processing", updated_at=claim_time).update(
            {"status":"completed", "response_json":response.model_dump_json(), "updated_at":datetime.now(timezone.utc)})
        if claimed != 1:
            db.rollback()
            raise HTTPException(status_code=409, detail="CHAT_REQUEST_LEASE_EXPIRED")
    chat_storage_service.append(db, user.id, session_id, "assistant", response.answer, response.language, {
        "request_id": response.request_id,
        "ai_model": response.ai_model,
        "ai_fallback_used": response.ai_fallback_used,
        "snapshot_id": response.snapshot_id,
        "operational_trace": response.operational_trace,
        "marine_snapshot": response.marine_snapshot.model_dump(mode="json") if response.marine_snapshot else None,
        "sources": response.sources_used,
        "risk_level": response.risk_level,
        "connectivity_mode": response.connectivity_mode,
        "language": response.language,
        "weather": response.weather,
        "nearest_pfz": response.nearest_pfz,
        "boundary": response.boundary,
        "switch_location": response.switch_location,
    })
    conversation = chat_storage_service._owned(db, user.id, session_id)
    if conversation and str(conversation.title) == "New conversation":
        setattr(conversation, "title", request.message[:80])
    db.commit()
    return response


@app.get("/api/recommendations")
def get_recommendations_endpoint(
    req: Request,
    lat: float = Query(18.9220, ge=-90, le=90, allow_inf_nan=False),
    lon: float = Query(72.8347, ge=-180, le=180, allow_inf_nan=False),
    date: Optional[str] = Query(None),
    question: Optional[str] = Query(None, max_length=8000),
):
    """Delivers reliable operational recommendations together with the supporting evidence and reasoning used to derive each response."""
    rate_limiter.check("recommendations", f"ip:{get_client_ip(req)}", limit=30, window_seconds=60)
    q_date = date or _today_ist_iso()
    q_text = question or "Provide comprehensive marine safety, fishing, and navigational recommendations."
    res = _process_orca_query(
        question_raw=q_text,
        lat=lat,
        lon=lon,
        query_date=q_date,
        requested_lang="en",
    )
    return {
        "location": {"lat": lat, "lon": lon},
        "date": q_date,
        "recommendations": res.get("recommendations", []),
        "evidence_summary": {
            "weather": res.get("weather"),
            "risk_level": res.get("risk_level"),
            "nearest_pfz": res.get("nearest_pfz"),
            "route": res.get("route"),
            "geofences": res.get("geofences"),
            "alerts": res.get("alerts"),
            "boundary": res.get("boundary"),
            "ocean_analytics": res.get("ocean_analytics"),
            "ecology": res.get("ecology"),
            "zone_avoidance": res.get("zone_avoidance"),
            "tide": res.get("tide"),
        },
        "reasoning_trace": res.get("reasoning", []),
        "sources_used": res.get("sources_used", []),
    }


@app.get("/api/analytics/ocean")
def get_ocean_analytics_endpoint(
    lat: float = Query(18.9220, ge=-90, le=90, allow_inf_nan=False),
    lon: float = Query(72.8347, ge=-180, le=180, allow_inf_nan=False),
    region: Optional[str] = Query(None),
):
    """Returns satellite ocean color, chlorophyll-a concentration, and thermal front analytics."""
    from app.services.satellite.mosdac_service import mosdac_service
    if mosdac_service.is_configured:
        obs = mosdac_service.get_satellite_observations(lat=lat, lon=lon)
        if obs.get("status") == "HEALTHY":
            return obs
    raise HTTPException(status_code=503, detail="SATELLITE_OBSERVATIONS_UNAVAILABLE")


@app.get("/api/satellite/status")
def get_satellite_status():
    """Returns status and metadata for ISRO MOSDAC satellite integration."""
    from app.services.satellite.mosdac_service import mosdac_service
    return mosdac_service.get_satellite_observations(lat=18.9220, lon=72.8347)



@app.get("/api/analytics/productivity")
def get_productivity_decline_endpoint(
    region: str = Query("Maharashtra Coast"),
    lat: float = Query(18.9220, ge=-90, le=90, allow_inf_nan=False),
    lon: float = Query(72.8347, ge=-180, le=180, allow_inf_nan=False),
):
    """Returns marine ecological root-cause analysis for fish productivity and catch decline."""
    raise HTTPException(status_code=503, detail="HISTORICAL_CATCH_OBSERVATIONS_UNAVAILABLE")



@app.get("/api/analytics/zone-avoidance")
def get_zone_avoidance_endpoint(
    lat: float = Query(18.9220, ge=-90, le=90, allow_inf_nan=False),
    lon: float = Query(72.8347, ge=-180, le=180, allow_inf_nan=False),
):
    """Returns evaluated zones to avoid due to hazardous marine conditions or geofencing restrictions."""
    weather = get_marine_weather(provider=weather_provider, lat=lat, lon=lon, date=_today_ist_iso())
    geofences = evaluate_vessel_geofences(lat, lon)
    pfz_zones = get_pfz_zones_evidence(provider=pfz_provider, lat=lat, lon=lon, wave_height_m=weather.wave_height_m)
    evidence = evaluate_zone_avoidance(lat=lat, lon=lon, weather=weather, geofences=geofences, candidate_pfz=pfz_zones)
    return evidence.model_dump()


class TripEconomicsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    origin_lat: float = Field(..., ge=-90, le=90, allow_inf_nan=False)
    origin_lon: float = Field(..., ge=-180, le=180, allow_inf_nan=False)
    vessel_class: Optional[str] = Field(default="motorized_gillnetter", max_length=40)
    fuel_price_inr: float = Field(default=95.0, ge=1.0, le=1000.0, allow_inf_nan=False)
    target_lat: Optional[float] = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    target_lon: Optional[float] = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    one_way_distance_km: Optional[float] = Field(default=None, ge=0.1, le=2000.0, allow_inf_nan=False)
    wave_height_m: Optional[float] = Field(default=None, ge=0.0, le=30.0, allow_inf_nan=False)
    wind_speed_kmh: Optional[float] = Field(default=None, ge=0.0, le=300.0, allow_inf_nan=False)
    pfz_zones: Optional[List[Dict[str, Any]]] = None


@app.post("/api/marine/trip-economics")
def compute_trip_economics_post(request: TripEconomicsRequest):
    """Calculates heuristic transit time, fuel burn, INR cost, and PFZ savings."""
    return calculate_trip_economics(
        origin_lat=request.origin_lat,
        origin_lon=request.origin_lon,
        vessel_class=request.vessel_class,
        fuel_price_inr=request.fuel_price_inr,
        target_lat=request.target_lat,
        target_lon=request.target_lon,
        one_way_distance_km=request.one_way_distance_km,
        wave_height_m=request.wave_height_m,
        wind_speed_kmh=request.wind_speed_kmh,
        pfz_zones=request.pfz_zones,
    )


@app.get("/api/marine/trip-economics")
def compute_trip_economics_get(
    origin_lat: float = Query(18.9220, ge=-90, le=90, allow_inf_nan=False),
    origin_lon: float = Query(72.8347, ge=-180, le=180, allow_inf_nan=False),
    vessel_class: Optional[str] = Query("motorized_gillnetter"),
    fuel_price_inr: float = Query(95.0, ge=1.0, le=1000.0, allow_inf_nan=False),
    target_lat: Optional[float] = Query(None, ge=-90, le=90, allow_inf_nan=False),
    target_lon: Optional[float] = Query(None, ge=-180, le=180, allow_inf_nan=False),
    one_way_distance_km: Optional[float] = Query(None, ge=0.1, le=2000.0, allow_inf_nan=False),
):
    """GET helper for quick vessel trip & fuel economics estimation."""
    return calculate_trip_economics(
        origin_lat=origin_lat,
        origin_lon=origin_lon,
        vessel_class=vessel_class,
        fuel_price_inr=fuel_price_inr,
        target_lat=target_lat,
        target_lon=target_lon,
        one_way_distance_km=one_way_distance_km,
    )


@app.get("/api/marine/tide/lunar-estimate")
def get_lunar_tide_estimate_endpoint(
    lat: float = Query(18.9220, ge=-90, le=90, allow_inf_nan=False),
    lon: float = Query(72.8347, ge=-180, le=180, allow_inf_nan=False),
    date: Optional[str] = Query(None),
):
    """Returns clearly labeled non-authoritative astronomical lunar-phase & tidal window estimate."""
    return compute_lunar_tide_estimate(lat=lat, lon=lon, target_date=date)


@app.get("/api/marine/tide")
def get_marine_tide_endpoint(
    lat: float = Query(18.9220, ge=-90, le=90, allow_inf_nan=False),
    lon: float = Query(72.8347, ge=-180, le=180, allow_inf_nan=False),
):
    """Returns authoritative harmonic tidal predictions when WorldTides or Stormglass is configured."""
    tide = get_authoritative_tide(lat=lat, lon=lon)
    if tide is not None:
        return tide
    raise HTTPException(status_code=503, detail="TIDE_FEED_UNAVAILABLE")
