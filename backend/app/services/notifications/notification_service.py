"""
Coastal Safety Notification and Anomaly Monitoring Service for Matsya (powered by ORCA).

Monitors live marine telemetry, international maritime boundary (IMBL) proximity,
marine protected area (MPA) reserves, and trajectory anomalies.
"""
from collections import OrderedDict
import copy
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set

from app.models.notification_models import (
    NotificationCategory,
    NotificationSeverity,
    NotificationsResponse,
    SafetyNotification,
)
from app.services.location.coastal_distance import haversine_distance_km

logger = logging.getLogger(__name__)


class NotificationService:
    """Core Notification & Safety Monitoring Service (DB-backed for H5)."""

    def __init__(self, max_in_memory: int = 2000):
        self._notifications: OrderedDict[str, SafetyNotification] = OrderedDict()
        self._global_read_by_user: Dict[str, Set[str]] = {}
        self._max_in_memory = max_in_memory

    @staticmethod
    def _row_to_model(row: Any, is_read_override: Optional[bool] = None) -> SafetyNotification:
        import json

        try:
            category = NotificationCategory(str(row.category).upper())
        except ValueError:
            category = NotificationCategory.SYSTEM
        try:
            severity = NotificationSeverity(str(row.severity).upper())
        except ValueError:
            severity = NotificationSeverity.INFO

        ts = row.created_at
        if ts is not None:
            ts_utc = ts.astimezone(timezone.utc) if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)
            timestamp_iso = ts_utc.isoformat()
        else:
            timestamp_iso = datetime.now(timezone.utc).isoformat()

        metadata = None
        if getattr(row, "metadata_json", None):
            try:
                parsed = json.loads(row.metadata_json)
                if isinstance(parsed, dict):
                    metadata = parsed
            except (ValueError, TypeError):
                metadata = None

        return SafetyNotification(
            id=row.id,
            user_id=row.user_id if row.user_id else "global",
            title=row.title,
            message=row.message,
            severity=severity,
            category=category,
            source=row.source or "Matsya Safety Engine",
            timestamp=timestamp_iso,
            is_read=bool(row.is_read) if is_read_override is None else bool(is_read_override),
            language=row.language or "en",
            translated_title=row.translated_title,
            translated_message=row.translated_message,
            action_link=row.action_link,
            metadata=metadata,
        )

    def _present(self, notif: SafetyNotification, user_id: Optional[str]) -> SafetyNotification:
        if notif.user_id in ("global", None) and user_id:
            user_reads = self._global_read_by_user.get(user_id)
            if user_reads and notif.id in user_reads and not notif.is_read:
                return notif.model_copy(update={"is_read": True})
        return notif

    def get_notifications_for_user(
        self,
        user_id: Optional[str] = None,
        *,
        category: Optional[str] = None,
        unread_only: bool = False,
        limit: int = 100,
    ) -> NotificationsResponse:
        """Retrieves notifications for user or global broadcast directly from the database."""
        try:
            from app.db.session import get_db_context
            from app.repositories import NotificationRepository

            with get_db_context() as db:
                rows = NotificationRepository.list_for_user(
                    db,
                    user_id=user_id,
                    limit=limit,
                    category=category,
                )
                global_ids = [r.id for r in rows if r.user_id in (None, "global")]
                read_global_ids = (
                    NotificationRepository.get_global_read_ids(db, user_id, global_ids)
                    if user_id and global_ids
                    else set()
                )
                items = [
                    self._row_to_model(
                        r,
                        is_read_override=bool(r.is_read or (r.id in read_global_ids)),
                    )
                    for r in rows
                ]
            unread = sum(1 for n in items if not n.is_read)
            if unread_only:
                items = [n for n in items if not n.is_read]
            return NotificationsResponse(
                unread_count=unread,
                notifications=items,
            )
        except Exception as exc:
            logger.debug("Falling back to in-memory notification list: %s", type(exc).__name__)

        items = list(self._notifications.values())
        if user_id:
            items = [self._present(n, user_id) for n in items if n.user_id in (user_id, "global", None)]
        else:
            items = [n for n in items if n.user_id in ("global", None)]
        if category:
            items = [n for n in items if n.category.value == category.upper()]

        items.sort(key=lambda x: x.timestamp, reverse=True)
        unread = sum(1 for n in items if not n.is_read)
        if unread_only:
            items = [n for n in items if not n.is_read]

        return NotificationsResponse(
            unread_count=unread,
            notifications=items,
        )

    def mark_as_read(self, notification_id: str, user_id: Optional[str] = None) -> Optional[SafetyNotification]:
        """Marks a notification as read durably in the database."""
        try:
            from app.db.session import get_db_context
            from app.repositories import NotificationRepository

            with get_db_context() as db:
                row = NotificationRepository.get_by_id(db, notification_id)
                if row is None:
                    return None
                is_global = row.user_id in (None, "global")
                if user_id is not None:
                    if not is_global and row.user_id != user_id:
                        return None
                    if is_global:
                        NotificationRepository.mark_global_read(db, user_id, notification_id)
                        self._global_read_by_user.setdefault(user_id, set()).add(notification_id)
                        return self._row_to_model(row, is_read_override=True)
                row.is_read = True
                db.flush()
                cached = self._notifications.get(notification_id)
                if cached is not None:
                    cached.is_read = True
                return self._row_to_model(row, is_read_override=True)
        except Exception as exc:
            logger.debug("Notification mark_as_read DB fallback: %s", type(exc).__name__)

        notif = self._notifications.get(notification_id)
        if notif is None:
            return None
        if user_id is not None:
            if notif.user_id not in (user_id, "global", None):
                return None
            if notif.user_id in ("global", None):
                self._global_read_by_user.setdefault(user_id, set()).add(notification_id)
                return notif.model_copy(update={"is_read": True})

        notif.is_read = True
        return notif

    def mark_all_as_read(self, user_id: Optional[str] = None) -> int:
        """Marks all user-scoped and global notifications as read durably for the authenticated user."""
        if not user_id:
            return 0
        try:
            from app.db.session import get_db_context
            from app.repositories import NotificationRepository

            with get_db_context() as db:
                count = NotificationRepository.mark_all_read(db, user_id)
            user_reads = self._global_read_by_user.setdefault(user_id, set())
            for n in self._notifications.values():
                if n.user_id == user_id:
                    n.is_read = True
                elif n.user_id in ("global", None):
                    user_reads.add(n.id)
            return count
        except Exception as exc:
            logger.debug("Notification mark_all_as_read DB fallback: %s", type(exc).__name__)

        count = 0
        user_reads = self._global_read_by_user.setdefault(user_id, set())
        for n in self._notifications.values():
            if n.user_id == user_id:
                if not n.is_read:
                    n.is_read = True
                    count += 1
            elif n.user_id in ("global", None):
                if not n.is_read and n.id not in user_reads:
                    user_reads.add(n.id)
                    count += 1
        return count

    def add_notification(self, notif: SafetyNotification) -> SafetyNotification:
        self._notifications[notif.id] = notif
        self._notifications.move_to_end(notif.id)
        while len(self._notifications) > self._max_in_memory:
            self._notifications.popitem(last=False)
        try:
            from app.db.session import get_db_context
            from app.db.models import Notification as DBNotification
            from app.repositories import NotificationRepository
            import json
            with get_db_context() as db:
                db_notif = DBNotification(
                    id=notif.id,
                    user_id=notif.user_id if notif.user_id not in (None, "global") else None,
                    category=notif.category.value if hasattr(notif.category, "value") else str(notif.category),
                    severity=notif.severity.value if hasattr(notif.severity, "value") else str(notif.severity),
                    title=notif.title,
                    message=notif.message,
                    source=notif.source,
                    is_read=notif.is_read,
                    language=notif.language or "en",
                    translated_title=notif.translated_title,
                    translated_message=notif.translated_message,
                    action_link=notif.action_link,
                    metadata_json=json.dumps(notif.metadata) if notif.metadata else None,
                    created_at=datetime.now(timezone.utc),
                )
                NotificationRepository.create_notification(db, db_notif)
        except Exception as e:
            logger.debug(f"Notification DB persistence: {e}")
        return notif

    def create_sos_notification(
        self,
        *,
        user_id: str,
        sos_id: str,
        status_label: str,
        assigned_mrcc: str,
        notes: Optional[str] = None,
    ) -> SafetyNotification:
        """Creates a durable in-app SOS status notification for the reporting user."""
        normalized = (status_label or "RECEIVED").strip().upper()
        severity_map = {
            "RECEIVED": NotificationSeverity.CRITICAL,
            "ACTIVE_BEACON_DISPATCHED": NotificationSeverity.CRITICAL,
            "RESPONDING": NotificationSeverity.HIGH,
            "ACKNOWLEDGED": NotificationSeverity.HIGH,
            "DISPATCHED": NotificationSeverity.HIGH,
            "RESCUE_IN_PROGRESS": NotificationSeverity.HIGH,
            "RESOLVED": NotificationSeverity.INFO,
        }
        title_map = {
            "RECEIVED": f"SOS recorded ({sos_id})",
            "RESPONDING": f"SOS desk responding ({sos_id})",
            "ACKNOWLEDGED": f"SOS acknowledged ({sos_id})",
            "DISPATCHED": f"SOS response dispatched ({sos_id})",
            "RESCUE_IN_PROGRESS": f"SOS rescue in progress ({sos_id})",
            "RESOLVED": f"SOS marked resolved ({sos_id})",
        }
        title = title_map.get(normalized, f"SOS status updated: {normalized} ({sos_id})")
        if normalized == "RECEIVED":
            message = (
                f"Your SOS request {sos_id} was recorded for {assigned_mrcc}. "
                "For immediate life-safety help, call 112 or Indian Coast Guard 1554."
            )
        elif normalized == "RESOLVED":
            message = f"Your SOS request {sos_id} ({assigned_mrcc}) has been marked resolved by the monitoring desk."
        else:
            message = (
                f"Your SOS request {sos_id} status changed to {normalized.replace('_', ' ')} "
                f"({assigned_mrcc})."
            )
        if notes:
            message = f"{message} {notes.strip()}"
        return self.add_notification(
            SafetyNotification(
                id=str(uuid.uuid4()),
                user_id=user_id,
                title=title,
                message=message,
                severity=severity_map.get(normalized, NotificationSeverity.HIGH),
                category=NotificationCategory.SOS,
                source="Matsya SOS Desk",
                timestamp=datetime.now(timezone.utc).isoformat(),
                is_read=False,
                action_link="/services",
                metadata={"sos_id": sos_id, "status": normalized, "assigned_mrcc": assigned_mrcc},
            )
        )

    def create_system_notice(
        self,
        *,
        title: str,
        message: str,
        severity: NotificationSeverity = NotificationSeverity.INFO,
        user_id: Optional[str] = None,
        action_link: Optional[str] = None,
        source: str = "Matsya System",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> SafetyNotification:
        """Creates a durable in-app system notice (global or user-targeted)."""
        return self.add_notification(
            SafetyNotification(
                id=str(uuid.uuid4()),
                user_id=user_id or "global",
                title=title.strip(),
                message=message.strip(),
                severity=severity,
                category=NotificationCategory.SYSTEM,
                source=source,
                timestamp=datetime.now(timezone.utc).isoformat(),
                is_read=False,
                action_link=action_link,
                metadata=metadata,
            )
        )

    def _has_recent_alert(self, user_id: str, category: NotificationCategory, title: str, window_seconds: int = 600) -> bool:
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=window_seconds)
        try:
            from app.db.session import get_db_context
            from app.repositories import NotificationRepository

            with get_db_context() as db:
                return NotificationRepository.has_recent_alert(
                    db,
                    user_id=user_id,
                    category=category.value if hasattr(category, "value") else str(category),
                    title=title,
                    cutoff=cutoff,
                )
        except Exception:
            pass
        for existing in reversed(self._notifications.values()):
            if existing.user_id == user_id and existing.category == category and existing.title == title:
                try:
                    ts = datetime.fromisoformat(existing.timestamp.replace("Z", "+00:00"))
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=timezone.utc)
                    if ts >= cutoff:
                        return True
                except ValueError:
                    pass
        return False

    def evaluate_location_alerts(
        self,
        lat: float,
        lon: float,
        previous_lat: Optional[float] = None,
        previous_lon: Optional[float] = None,
        user_id: Optional[str] = None,
        wave_height_m: Optional[float] = None,
        wind_gusts_kmh: Optional[float] = None,
        persist: bool = True,
    ) -> List[SafetyNotification]:
        """
        Dynamically analyzes coordinates and generates safety notifications when conditions warrant.
        """
        generated_alerts: List[SafetyNotification] = []
        now_iso = datetime.now(timezone.utc).isoformat()
        target_uid = user_id or "global"

        def emit(alert: SafetyNotification) -> None:
            if persist:
                if user_id and self._has_recent_alert(user_id, alert.category, alert.title):
                    return
                self.add_notification(alert)
            generated_alerts.append(alert)

        # 1. IMBL India-Pakistan Proximity Check (Sir Creek sector ~23.5N, 68.1E)
        dist_imbl_pak = haversine_distance_km(lat, lon, 23.25, 68.00)
        if dist_imbl_pak < 35.0:  # < ~19 NM
            alert = SafetyNotification(
                id=str(uuid.uuid4()),
                user_id=target_uid,
                title="⚠️ CRITICAL: India-Pakistan IMBL Proximity Warning",
                message=f"Vessel is {dist_imbl_pak:.1f} km from the India-Pakistan International Maritime Boundary Line. Maintain safe heading to avoid border crossing.",
                severity=NotificationSeverity.CRITICAL,
                category=NotificationCategory.GEOFENCE,
                source="Matsya Spatial Geofence Engine",
                timestamp=now_iso,
                is_read=False,
            )
            emit(alert)

        # 2. IMBL India-Sri Lanka Check (Palk Strait ~9.3N, 79.3E)
        dist_imbl_sl = haversine_distance_km(lat, lon, 9.35, 79.25)
        if dist_imbl_sl < 25.0:  # < ~13 NM
            alert = SafetyNotification(
                id=str(uuid.uuid4()),
                user_id=target_uid,
                title="⚠️ WARNING: Palk Strait IMBL Proximity",
                message=f"Vessel is {dist_imbl_sl:.1f} km from Sri Lanka Maritime Border in Palk Strait. Strict naval surveillance active.",
                severity=NotificationSeverity.HIGH,
                category=NotificationCategory.GEOFENCE,
                source="Matsya Spatial Geofence Engine",
                timestamp=now_iso,
                is_read=False,
            )
            emit(alert)

        # 3. Marine Protected Area (Gulf of Mannar ~8.9N, 78.9E)
        dist_mpa = haversine_distance_km(lat, lon, 8.90, 78.90)
        if dist_mpa < 15.0:
            alert = SafetyNotification(
                id=str(uuid.uuid4()),
                user_id=target_uid,
                title="🛑 Marine Protected Area (Gulf of Mannar)",
                message=f"You are {dist_mpa:.1f} km from Gulf of Mannar Marine National Park. Mechanized commercial trawling strictly prohibited by law.",
                severity=NotificationSeverity.HIGH,
                category=NotificationCategory.GEOFENCE,
                source="Ministry of Environment & Forests",
                timestamp=now_iso,
                is_read=False,
            )
            emit(alert)

        # 4. Severe Wave & Gust Telemetry Alerts
        if (wave_height_m is not None and wave_height_m >= 2.5) or (wind_gusts_kmh is not None and wind_gusts_kmh >= 50.0):
            alert = SafetyNotification(
                id=str(uuid.uuid4()),
                user_id=target_uid,
                title="⚠️ Severe Sea Condition Alert",
                message=f"Matsya threshold alert. Wave height (m): {wave_height_m if wave_height_m is not None else 'unavailable'}; wind gusts (km/h): {wind_gusts_kmh if wind_gusts_kmh is not None else 'unavailable'}. Consult official advisories.",
                severity=NotificationSeverity.CRITICAL,
                category=NotificationCategory.WEATHER,
                source="Matsya heuristic from supplied measurements",
                timestamp=now_iso,
                is_read=False,
            )
            emit(alert)

        # 5. Anomaly Detection (Vessel heading rapidly towards restricted zone)
        if previous_lat is not None and previous_lon is not None:
            prev_dist = haversine_distance_km(previous_lat, previous_lon, 23.25, 68.00)
            curr_dist = dist_imbl_pak
            # If moved closer by > 5km towards IMBL
            if prev_dist - curr_dist > 5.0 and curr_dist < 45.0:
                alert = SafetyNotification(
                    id=str(uuid.uuid4()),
                    user_id=target_uid,
                    title="⚠️ Matsya Trajectory Anomaly Warning",
                    message=f"Vessel course vector is closing distance toward restricted boundary ({curr_dist:.1f} km remaining). Please verify navigation plan.",
                    severity=NotificationSeverity.HIGH,
                    category=NotificationCategory.ANOMALY,
                    source="Matsya Anomaly Engine",
                    timestamp=now_iso,
                    is_read=False,
                )
                emit(alert)

        return generated_alerts


notification_service = NotificationService()
