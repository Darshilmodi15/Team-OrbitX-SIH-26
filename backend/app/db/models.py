"""
Comprehensive Normalized SQLAlchemy Models for Matsya (powered by ORCA) (SIH 2026).
Defines 16 relational tables covering identity, location, preferences, government alerts,
documents, emergency SAR, marine telemetry observations, PFZ, geofences, notifications,
chat history, SOS distress logs, audit trails, and system settings.
"""
from datetime import datetime, timezone
import json
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def generate_uuid() -> str:
    """Generates standard UUID4 string."""
    return str(uuid.uuid4())


# =========================================================================
# 1. Identity & Profile Tables
# =========================================================================

class User(Base):
    """Primary User account supporting Fishermen, Coastal Officers, and Admins."""
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(255), unique=True, nullable=True, index=True)
    google_subject: Mapped[Optional[str]] = mapped_column(String(255), unique=True, nullable=True, index=True)
    mobile_number: Mapped[Optional[str]] = mapped_column(String(20), unique=True, nullable=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    password_salt: Mapped[str] = mapped_column(String(64), nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(10), default="en", nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(30), default="USER", nullable=False, index=True)  # USER, GOVERNMENT, SUPER_ADMIN
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    email_verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    founder_email_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    email_opted_out: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    email_opt_out_reason: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    phone_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    location_permission_status: Mapped[str] = mapped_column(String(20), default="prompt", nullable=False)
    location_sharing_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), onupdate=func.now(), nullable=False)
    last_login: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    locations: Mapped[List["UserLocation"]] = relationship("UserLocation", back_populates="user", cascade="all, delete-orphan")
    preferences: Mapped[Optional["UserPreference"]] = relationship("UserPreference", back_populates="user", uselist=False, cascade="all, delete-orphan")
    government_profile: Mapped[Optional["GovernmentUser"]] = relationship("GovernmentUser", back_populates="user", uselist=False, cascade="all, delete-orphan")
    notification_preferences: Mapped[Optional["NotificationPreference"]] = relationship("NotificationPreference", back_populates="user", uselist=False, cascade="all, delete-orphan")
    notifications: Mapped[List["Notification"]] = relationship("Notification", back_populates="user", cascade="all, delete-orphan")
    chat_messages: Mapped[List["ChatHistory"]] = relationship("ChatHistory", back_populates="user", cascade="all, delete-orphan")
    conversations: Mapped[List["Conversation"]] = relationship("Conversation", back_populates="user", cascade="all, delete-orphan")
    sos_requests: Mapped[List["SOSRequest"]] = relationship("SOSRequest", back_populates="user", cascade="all, delete-orphan")
    audit_logs: Mapped[List["AuditLog"]] = relationship("AuditLog", back_populates="user")
    email_verification_otps: Mapped[List["EmailVerificationOTP"]] = relationship("EmailVerificationOTP", back_populates="user", cascade="all, delete-orphan")
    live_location_tracks: Mapped[List["LiveLocationTrack"]] = relationship("LiveLocationTrack", back_populates="user", cascade="all, delete-orphan")


class UserLocation(Base):
    """Historical and active spatial coordinates recorded for a user / vessel."""
    __tablename__ = "user_locations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    longitude: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    accuracy_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    coastal_distance_km: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    location_source: Mapped[str] = mapped_column(String(50), default="GPS", nullable=False)  # GPS, Manual, Cell
    is_coastal: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    coastal_region: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped[Optional["User"]] = relationship("User", back_populates="locations")


class LiveLocationTrack(Base):
    """Explicit-consent live GPS sharing track points with automatic expiry."""
    __tablename__ = "live_location_tracks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    session_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    accuracy_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    speed_mps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    heading_deg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    stopped_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False, index=True)

    user: Mapped["User"] = relationship("User", back_populates="live_location_tracks")

    __table_args__ = (
        Index("ix_live_location_tracks_user_active", "user_id", "is_active", "expires_at"),
    )


class UserPreference(Base):
    """User operational preferences and accessibility parameters."""
    __tablename__ = "user_preferences"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    preferred_language: Mapped[str] = mapped_column(String(10), default="en", nullable=False)
    voice_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    location_tracking_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    vessel_class: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped["User"] = relationship("User", back_populates="preferences")


class GovernmentUser(Base):
    """Extended official credentials and authority profile for Government and Inspector roles."""
    __tablename__ = "government_users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    department: Mapped[str] = mapped_column(String(255), nullable=False)
    designation: Mapped[str] = mapped_column(String(255), nullable=False)
    jurisdiction_region: Mapped[str] = mapped_column(String(255), default="National", nullable=False, index=True)
    badge_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped["User"] = relationship("User", back_populates="government_profile")


# =========================================================================
# 2. Government Portals, Circulars & Documents
# =========================================================================

class GovernmentAlert(Base):
    """Official government circulars, monsoon fishing bans, and emergency advisories."""
    __tablename__ = "government_alerts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # e.g., GOV-ANN-2026-01
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    issuing_authority: Mapped[str] = mapped_column(String(255), nullable=False)
    state_or_national: Mapped[str] = mapped_column(String(255), default="National", nullable=False, index=True)
    publish_date: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    effective_dates: Mapped[str] = mapped_column(String(255), default="Immediate Effect", nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    full_text: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(100), default="General Fisheries Advisory", nullable=False, index=True)
    reference_number: Mapped[str] = mapped_column(String(100), nullable=False)
    document_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    severity: Mapped[str] = mapped_column(String(50), default="INFO", nullable=False, index=True)
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    radius_km: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    valid_from: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_until: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    published_by: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    is_urgent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), onupdate=func.now(), nullable=False)


class GovernmentDocument(Base):
    """Metadata repository for official PDF guidelines, PMMSY scheme forms, and SOP handbooks."""
    __tablename__ = "government_documents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # e.g., DOC-01
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    department: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    file_size_kb: Mapped[int] = mapped_column(Integer, default=450, nullable=False)
    publish_date: Mapped[str] = mapped_column(String(20), default="2026-01-15", nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    download_url: Mapped[str] = mapped_column(String(500), default="#", nullable=False)
    document_hash: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)


# =========================================================================
# 3. Emergency Directory & Maritime SAR
# =========================================================================

class EmergencyContact(Base):
    """Maritime SAR helplines, Coast Guard coordination centers, and coastal police dispatch."""
    __tablename__ = "emergency_contacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    agency_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    organization: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    helpline: Mapped[str] = mapped_column(String(50), nullable=False)
    phone_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    alternate_phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    radio_channel: Mapped[str] = mapped_column(String(100), default="VHF Channel 16", nullable=False)
    state: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    district: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    region: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(100), default="Maritime SAR", nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)


class SOSRequest(Base):
    """Emergency SOS distress broadcasts, GMDSS MAYDAY messages, and rescue tracking."""
    __tablename__ = "sos_requests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # e.g., SOS-A1B2C3D4
    user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    vessel_name: Mapped[str] = mapped_column(String(255), default="Fishing Craft / Motor Vessel", nullable=False)
    registration_no: Mapped[str] = mapped_column(String(100), default="IND-VESSEL", nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    longitude: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    crew_count: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    emergency_nature: Mapped[str] = mapped_column(String(100), default="Engine Failure / Adrift at Sea", nullable=False, index=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    contact_phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    contact_phone_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reporter_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    accuracy_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    location_timestamp: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="ACTIVE_BEACON_DISPATCHED", nullable=False, index=True)
    assigned_mrcc: Mapped[str] = mapped_column(String(255), nullable=False)
    mayday_message: Mapped[str] = mapped_column(Text, nullable=False)
    emergency_hotlines_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recorded_telemetry_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False, index=True)

    user: Mapped[Optional["User"]] = relationship("User", back_populates="sos_requests")


# =========================================================================
# 4. Ocean Intelligence: Telemetry, PFZ & Geofences
# =========================================================================

class MarineObservation(Base):
    """Selected historical oceanographic observations for trend analysis and before-vs-after comparison."""
    __tablename__ = "marine_observations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    latitude: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    longitude: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    region_cell: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    wave_height_m: Mapped[float] = mapped_column(Float, nullable=False)
    wave_period_s: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    wave_direction_deg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    wind_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False)
    wind_direction_deg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    wind_gust_kmh: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    cloud_cover_percent: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    visibility_km: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    precipitation_mm: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    sst_c: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    risk_level: Mapped[str] = mapped_column(String(20), default="SAFE", nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(100), default="INCOIS_OSF_WW3", nullable=False, index=True)
    resolution_method: Mapped[str] = mapped_column(String(100), default="exact", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_marine_obs_cell_timestamp", "region_cell", "timestamp"),
    )


class PFZZone(Base):
    """INCOIS Potential Fishing Zones (PFZ) oceanographic fronts."""
    __tablename__ = "pfz_zones"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # e.g., PFZ-VERAVAL-01
    zone_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    longitude: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    depth_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    species_json: Mapped[str] = mapped_column(Text, nullable=False)  # JSON array: ["Yellowfin Tuna", "Mackerel"]
    valid_date: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    distance_km: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    bearing_deg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(100), default="INCOIS_PFZ_MISSION", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)


class Geofence(Base):
    """Maritime boundaries, International Maritime Boundary Lines (IMBL), and Marine Protected Areas (MPA)."""
    __tablename__ = "geofences"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # e.g., GEOFENCE-IMBL-PAK-01
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    boundary_geojson: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    fence_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)  # IMBL, MPA, SECURITY, PORT, CORRIDOR
    severity: Mapped[str] = mapped_column(String(50), default="CRITICAL", nullable=False, index=True)
    threshold_nm: Mapped[float] = mapped_column(Float, default=5.0, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    coordinates_json: Mapped[str] = mapped_column(Text, nullable=False)  # JSON points / polygon
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)


# =========================================================================
# 5. Notifications & Preferences
# =========================================================================

class Notification(Base):
    """Targeted and broadcast coastal safety notifications."""
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    alert_id: Mapped[Optional[str]] = mapped_column(String(64), ForeignKey("government_alerts.id", ondelete="SET NULL"), nullable=True, index=True)
    category: Mapped[str] = mapped_column(String(50), default="WEATHER", nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(50), default="INFO", nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(100), default="Matsya Safety Engine", nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    language: Mapped[str] = mapped_column(String(10), default="en", nullable=False, index=True)
    translated_title: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    translated_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    action_link: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False, index=True)

    user: Mapped[Optional["User"]] = relationship("User", back_populates="notifications")


class NotificationPreference(Base):
    """User channel routing settings (SMS, WebPush, WhatsApp, alert threshold)."""
    __tablename__ = "notification_preferences"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    sms_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    push_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    whatsapp_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    product_emails_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    browser_chat_notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    alert_level_threshold: Mapped[str] = mapped_column(String(20), default="MODERATE", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped["User"] = relationship("User", back_populates="notification_preferences")


# =========================================================================
# 6. Chat History, Audit Logs & System Settings
# =========================================================================

class Conversation(Base):
    """User-owned chat thread. Ownership is always derived from the authenticated user."""
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), default="New conversation", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), onupdate=func.now(), nullable=False, index=True)

    user: Mapped["User"] = relationship("User", back_populates="conversations")
    messages: Mapped[List["ChatHistory"]] = relationship("ChatHistory", back_populates="conversation", cascade="all, delete-orphan", order_by="ChatHistory.created_at")


class ChatHistory(Base):
    """Multi-turn multilingual AI conversation logs."""
    __tablename__ = "chat_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    conversation_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=True, index=True)
    session_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # user, assistant, system
    message: Mapped[str] = mapped_column(Text, nullable=False)
    translated_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    intent: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    language: Mapped[str] = mapped_column(String(10), default="en", nullable=False, index=True)
    sources_used_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    risk_level: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False, index=True)

    user: Mapped[Optional["User"]] = relationship("User", back_populates="chat_messages")
    conversation: Mapped[Optional["Conversation"]] = relationship("Conversation", back_populates="messages")


class AuditLog(Base):
    """Governance audit trail for actions, logins, SOS triggers, and administrative overrides."""
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    resource_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    details_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False, index=True)

    user: Mapped[Optional["User"]] = relationship("User", back_populates="audit_logs")


class SystemSetting(Base):
    """Global system parameters, operational thresholds, and configuration settings."""
    __tablename__ = "system_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_encrypted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), onupdate=func.now(), nullable=False)


class DeviceSession(Base):
    """Revocable login reference; never stores a bearer token."""
    __tablename__ = "device_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user_agent: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    device_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    browser_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    os_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    approx_location: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class MarineSnapshotRecord(Base):
    """Immutable owner-scoped normalized marine evidence, shared by every device."""
    __tablename__ = "marine_snapshots"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    request_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)


class ChatRequestRecord(Base):
    """Durable idempotency across processes, reloads and upstream retries."""
    __tablename__ = "chat_requests"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    conversation_id: Mapped[str] = mapped_column(String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    response_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PushSubscriptionRecord(Base):
    """Browser Web Push subscription bound to an authenticated user."""
    __tablename__ = "push_subscriptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    endpoint: Mapped[str] = mapped_column(String(1024), unique=True, nullable=False)
    p256dh: Mapped[str] = mapped_column(String(255), nullable=False)
    auth: Mapped[str] = mapped_column(String(255), nullable=False)
    user_agent: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)


class PasswordResetToken(Base):
    """Hashed single-use short-lived password reset token."""
    __tablename__ = "password_reset_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)


class EmailVerificationOTP(Base):
    """Hashed 6-digit email verification OTP with expiry, attempt limit, and resend cooldown."""
    __tablename__ = "email_verification_otps"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False, index=True)

    user: Mapped["User"] = relationship("User", back_populates="email_verification_otps")


class UserFeedback(Base):
    """User-submitted product feedback (rating, message, optional contact) stored and forwarded to support."""
    __tablename__ = "user_feedback"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    contact: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    page_path: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    language: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    email_delivery_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False, index=True)


class EmailOutbox(Base):
    """Durable transactional email outbox processed asynchronously by the background worker."""
    __tablename__ = "email_outbox"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(160), unique=True, nullable=True, index=True)
    category: Mapped[str] = mapped_column(String(24), nullable=False, index=True)  # security, transactional, product, founder
    priority: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    to_address: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    from_address: Mapped[str] = mapped_column(String(255), nullable=False)
    reply_to: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    text_body: Mapped[str] = mapped_column(Text, nullable=False)
    html_body: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    language: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False, index=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    provider: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False, index=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_email_outbox_pending_poll", "status", "next_attempt_at", "priority"),
    )


class ChatMisuseLog(Base):
    """Audit log of flagged chat misuse messages for admin review and graduated warnings."""
    __tablename__ = "chat_misuse_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(String(64), nullable=False)
    warning_email_sent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False, index=True)


class UserNotificationRead(Base):
    """Per-user durable read receipt for broadcast/global notifications."""
    __tablename__ = "user_notification_reads"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    notification_id: Mapped[str] = mapped_column(String(36), ForeignKey("notifications.id", ondelete="CASCADE"), nullable=False, index=True)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False)

    __table_args__ = (
        Index("uq_user_notification_reads_pair", "user_id", "notification_id", unique=True),
    )


class FailedLoginEvent(Base):
    """Durable audit log of failed login attempts (time + reason code, NEVER passwords) (I3)."""
    __tablename__ = "failed_login_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    endpoint: Mapped[str] = mapped_column(String(32), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    identifier_masked: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), nullable=False, index=True)

    __table_args__ = (
        Index("ix_failed_login_created_reason", "created_at", "reason_code"),
    )


