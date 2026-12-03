"""
Emergency Services, Regional MRCC Routing, and SOS Distress Broadcast Service for Matsya (powered by ORCA).
"""
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.models.emergency_models import (
    EmergencyContact,
    EmergencyNature,
    SOSBroadcastRequest,
    SOSBroadcastResponse,
)

logger = logging.getLogger(__name__)

# National and Maritime Emergency Hotlines
NATIONAL_EMERGENCY_CONTACTS: List[EmergencyContact] = [
    EmergencyContact(
        agency_name="Indian Coast Guard (Maritime SAR)",
        helpline="1554",
        alternate_phone="+91-11-23384934",
        radio_channel="VHF Channel 16 (156.8 MHz) / 2182 kHz MF",
        region="All Indian Coastal & EEZ Waters",
        description="24x7 National Maritime Search and Rescue Coordination, Offshore Air & Naval Rescue",
    ),
    EmergencyContact(
        agency_name="Coastal Security Police (CSP)",
        helpline="1093",
        alternate_phone="112",
        radio_channel="VHF Marine Band Channel 16",
        region="All 10 Coastal States & Island UTs",
        description="Nearshore Patrol, Inshore Distress, Harbor Security & Fishermen Assistance",
    ),
    EmergencyContact(
        agency_name="National Emergency Support System",
        helpline="112",
        alternate_phone="100 / 108",
        radio_channel="Emergency Cellular Dispatch",
        region="National",
        description="All-in-one emergency dispatch (Police, Fire, Ambulance, Marine Police)",
    ),
    EmergencyContact(
        agency_name="National Disaster Response Force (NDRF)",
        helpline="1078",
        alternate_phone="+91-11-24363260",
        radio_channel="Disaster UHF/VHF",
        region="National Coastal Belt",
        description="Cyclone relief, storm surge evacuations, and specialized flood/marine disaster response",
    ),
    EmergencyContact(
        agency_name="Indian Ocean Tsunami Early Warning Centre (INCOIS)",
        helpline="040-23895011",
        alternate_phone="040-23895000",
        radio_channel="Satellite Broadcast / NAVTEX",
        region="Indian Ocean Basin",
        description="Real-time ocean storm surge, high swell alert, and tsunami early warning bulletin",
    ),
]

# State-by-State Coastal Emergency Directory
STATE_COASTAL_CONTACTS: List[EmergencyContact] = [
    EmergencyContact(
        agency_name="Gujarat Coastal Security & Okha Coast Guard",
        helpline="1093",
        alternate_phone="+91-286-2244101",
        radio_channel="VHF Channel 16",
        region="Gujarat",
        description="Covering Kutch, Okha, Porbandar, Veraval, and Gulf of Khambhat",
    ),
    EmergencyContact(
        agency_name="Maharashtra Coastal Police & MRCC Mumbai",
        helpline="1093",
        alternate_phone="+91-22-24388065",
        radio_channel="VHF Channel 16 / DSC 70",
        region="Maharashtra",
        description="Covering Mumbai Harbor, Sassoon Dock, Raigad, Ratnagiri, and Sindhudurg",
    ),
    EmergencyContact(
        agency_name="Goa Coastal Police Station (Panaji & Betul)",
        helpline="1093",
        alternate_phone="+91-832-2428581",
        radio_channel="VHF Channel 16",
        region="Goa",
        description="Covering North & South Goa coastal waters and Zuari/Mandovi estuaries",
    ),
    EmergencyContact(
        agency_name="Karnataka Coastal Security Police (Mangalore)",
        helpline="1093",
        alternate_phone="+91-824-2220801",
        radio_channel="VHF Channel 16",
        region="Karnataka",
        description="Covering Mangalore, Malpe, Udupi, Karwar, and Honnavar fisheries harbors",
    ),
    EmergencyContact(
        agency_name="Kerala Coastal Police & MRCC Kochi",
        helpline="1093",
        alternate_phone="+91-484-2215400",
        radio_channel="VHF Channel 16",
        region="Kerala",
        description="Covering Kochi, Vizhinjam, Kollam, Beypore, and Munambam coastal waters",
    ),
    EmergencyContact(
        agency_name="Tamil Nadu Coastal Security Group & MRCC Chennai",
        helpline="1093",
        alternate_phone="+91-44-23460405",
        radio_channel="VHF Channel 16 / 2182 kHz",
        region="Tamil Nadu",
        description="Covering Chennai, Palk Strait, Rameswaram, Tuticorin, and Kanyakumari",
    ),
    EmergencyContact(
        agency_name="Andhra Pradesh Coastal Police (Visakhapatnam)",
        helpline="1093",
        alternate_phone="+91-891-2565001",
        radio_channel="VHF Channel 16",
        region="Andhra Pradesh",
        description="Covering Visakhapatnam, Kakinada, Machilipatnam, and Krishnapatnam sectors",
    ),
    EmergencyContact(
        agency_name="Odisha Coastal Police & Coast Guard Paradip",
        helpline="1093",
        alternate_phone="+91-6722-222100",
        radio_channel="VHF Channel 16",
        region="Odisha",
        description="Covering Paradip, Dhamra, Puri, and Gahirmatha marine sanctuary waters",
    ),
    EmergencyContact(
        agency_name="West Bengal Coastal Police (Frazerganj & Haldia)",
        helpline="1093",
        alternate_phone="+91-3224-252100",
        radio_channel="VHF Channel 16",
        region="West Bengal",
        description="Covering Sunderbans Delta, Kakdwip, Digha, and Hooghly Estuary",
    ),
    EmergencyContact(
        agency_name="Andaman & Nicobar MRCC Port Blair",
        helpline="1554",
        alternate_phone="+91-3192-245530",
        radio_channel="VHF Channel 16 / HF 8291 kHz",
        region="Andaman & Nicobar",
        description="Covering Andaman Sea, Great Nicobar, Malacca Strait approach and EEZ waters",
    ),
]


class EmergencyService:
    """Core Emergency Services and Distress Broadcast Management."""

    def __init__(self):
        self._active_sos_records: Dict[str, SOSBroadcastResponse] = {}

    def get_all_emergency_contacts(self, region: Optional[str] = None) -> List[EmergencyContact]:
        """Returns national and regional emergency helpline directory."""
        if not region:
            return NATIONAL_EMERGENCY_CONTACTS + STATE_COASTAL_CONTACTS

        reg_clean = region.strip().lower()
        filtered = [
            c for c in STATE_COASTAL_CONTACTS
            if reg_clean in c.region.lower() or c.region.lower() in reg_clean
        ]
        return NATIONAL_EMERGENCY_CONTACTS + (filtered if filtered else STATE_COASTAL_CONTACTS)

    def route_to_mrcc(self, lat: float, lon: float) -> str:
        """
        Geographically routes coordinates to appropriate Maritime Rescue Coordination Centre.
        """
        if lon >= 90.0:
            return "MRCC Port Blair (Andaman & Nicobar) — Tel: 1554 / 03192-245530"
        elif lon >= 79.5:
            return "MRCC Chennai (East Coast Headquarters) — Tel: 1554 / 044-23460405"
        else:
            return "MRCC Mumbai (West Coast Headquarters) — Tel: 1554 / 022-24388065"

    def generate_mayday_transcript(
        self,
        vessel_name: str,
        reg_no: str,
        lat: float,
        lon: float,
        emergency_nature: EmergencyNature,
        crew_count: int,
        notes: str = "",
        accuracy_m: Optional[float] = None,
    ) -> str:
        """
        Generates standard IMO / GMDSS compliant MAYDAY voice transcript for VHF Ch 16 radio distress call.
        """
        lat_dir = "N" if lat >= 0 else "S"
        lon_dir = "E" if lon >= 0 else "W"
        pos_str = f"{abs(lat):.4f}° {lat_dir}, {abs(lon):.4f}° {lon_dir}"
        acc_str = f" (ACCURACY +/-{round(accuracy_m)} M)" if accuracy_m is not None else ""
        precise_line = f"PRECISE GPS: {lat:.6f}, {lon:.6f}{acc_str}.\n"

        extra_notes = f" ADDITIONAL DETAILS: {notes}." if notes else ""

        return (
            f"MAYDAY, MAYDAY, MAYDAY.\n"
            f"THIS IS {vessel_name.upper()}, REGISTRATION {reg_no.upper()}.\n"
            f"MAYDAY {vessel_name.upper()}.\n"
            f"POSITION: {pos_str}.\n"
            f"{precise_line}"
            f"NATURE OF DISTRESS: {emergency_nature.value.upper()}.\n"
            f"PEOPLE AFFECTED: {crew_count if crew_count else 'NOT YET PROVIDED'}.\n"
            f"{extra_notes}\n"
            f"REQUIRE IMMEDIATE RESCUE ASSISTANCE. OVER."
        )

    @staticmethod
    def _parse_location_timestamp(raw: Optional[str], fallback: datetime) -> datetime:
        if not raw:
            return fallback
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return parsed.astimezone(timezone.utc) if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return fallback

    def broadcast_sos(
        self,
        req: SOSBroadcastRequest,
        user_id: Optional[str] = None,
        reporter_user: Optional[Any] = None,
    ) -> SOSBroadcastResponse:
        """
        Processes instantaneous SOS distress beacon, logs precise telemetry, and formats hotlines.
        Note: Matsya records the SOS for coastal monitoring officers and does not dispatch rescue services.
        """
        now_utc = datetime.now(timezone.utc)
        location_ts = self._parse_location_timestamp(req.location_timestamp, now_utc)
        reporter_name = (
            (req.reporter_name or "").strip()
            or (getattr(reporter_user, "name", None) or "").strip()
            or None
        )
        user_phone = (getattr(reporter_user, "mobile_number", None) or "").strip() or None
        resolved_phone = (req.contact_phone or "").strip() or user_phone
        phone_verified = bool(
            resolved_phone
            and user_phone
            and resolved_phone == user_phone
            and getattr(reporter_user, "phone_verified", False)
        )

        sos_id = f"SOS-{uuid.uuid4().hex[:8].upper()}"
        assigned_mrcc = self.route_to_mrcc(req.lat, req.lon)
        mayday = self.generate_mayday_transcript(
            vessel_name=req.vessel_name or reporter_name or "Person requesting assistance",
            reg_no=req.registration_no or "NOT PROVIDED",
            lat=req.lat,
            lon=req.lon,
            emergency_nature=req.emergency_nature,
            crew_count=req.crew_count,
            notes=req.notes or "",
            accuracy_m=req.accuracy_m,
        )

        hotlines = [
            {"agency": "Indian Coast Guard SAR", "number": "1554", "type": "Toll Free (Sea SAR)"},
            {"agency": "Coastal Police Helpline", "number": "1093", "type": "State Coastal Police"},
            {"agency": "National Emergency Dispatch", "number": "112", "type": "Police / Medical / Fire"},
            {"agency": "NDRF Disaster Relief", "number": "1078", "type": "Disaster Helpline"},
        ]

        recorded_telemetry = {
            "lat": req.lat,
            "lon": req.lon,
            "accuracy_m": req.accuracy_m,
            "location_timestamp": location_ts.isoformat(),
            "reporter_name": reporter_name,
            "crew_count": req.crew_count,
            "emergency_nature": req.emergency_nature.value,
            "contact_phone": resolved_phone,
            "contact_phone_verified": phone_verified,
            "vessel_name": req.vessel_name,
            "registration_no": req.registration_no,
            "notes": req.notes or "",
            "location_name": req.location_name,
            "location_source": req.location_source,
        }

        response = SOSBroadcastResponse(
            sos_id=sos_id,
            status="RECEIVED",
            broadcast_timestamp=now_utc.isoformat(),
            assigned_mrcc=assigned_mrcc,
            mayday_message=mayday,
            emergency_hotlines=hotlines,
            recorded_telemetry=recorded_telemetry,
        )

        # Persist to database if available
        try:
            from app.db.session import get_db_context
            from app.db.models import SOSRequest as DBSOSRequest
            from app.repositories import EmergencyRepository
            import json
            with get_db_context() as db:
                db_sos = DBSOSRequest(
                    id=sos_id,
                    user_id=user_id,
                    vessel_name=req.vessel_name or reporter_name or "Person requesting assistance",
                    registration_no=req.registration_no or "NOT PROVIDED",
                    latitude=req.lat,
                    longitude=req.lon,
                    accuracy_m=req.accuracy_m,
                    reporter_name=reporter_name,
                    location_timestamp=location_ts,
                    crew_count=req.crew_count,
                    emergency_nature=req.emergency_nature.value if hasattr(req.emergency_nature, "value") else str(req.emergency_nature),
                    notes=req.notes or "",
                    contact_phone=resolved_phone,
                    contact_phone_verified=phone_verified,
                    status="RECEIVED",
                    assigned_mrcc=assigned_mrcc,
                    mayday_message=mayday,
                    emergency_hotlines_json=json.dumps(hotlines),
                    recorded_telemetry_json=json.dumps(recorded_telemetry),
                    created_at=now_utc,
                )
                EmergencyRepository.create_sos(db, db_sos)
        except Exception as e:
            from fastapi import HTTPException
            logger.warning("SOS persistence failed: %s", type(e).__name__)
            raise HTTPException(status_code=503, detail="SOS_STORAGE_UNAVAILABLE")

        logger.info("SOS request stored: %s", sos_id)

        # Optional env-configured SMS dispatch to emergency duty officers
        try:
            import os
            from app.services.sms import get_sms_transport, is_sms_configured
            recipients_raw = os.getenv("SOS_ALERT_RECIPIENTS", "").strip()
            if recipients_raw and is_sms_configured():
                transport = get_sms_transport()
                acc_note = f" (+/-{round(req.accuracy_m)}m)" if req.accuracy_m is not None else ""
                sms_body = (
                    f"Matsya SOS {sos_id}: {req.emergency_nature.value} at "
                    f"{req.lat:.6f},{req.lon:.6f}{acc_note} ({req.location_name or 'Unspecified'}). "
                    f"Reporter: {reporter_name or 'Unknown'} {resolved_phone or ''}. "
                    f"MRCC: {assigned_mrcc}"
                )
                for dest in recipients_raw.split(","):
                    if dest.strip():
                        transport.send(dest.strip(), sms_body)
        except Exception as sms_err:
            logger.warning("Optional SOS SMS alert skipped: %s", type(sms_err).__name__)

        return response

    def update_details(self, sos_id, user_id, request):
        from fastapi import HTTPException
        from app.db.session import get_db_context
        from app.db.models import SOSRequest
        import json
        try:
            with get_db_context() as db:
                row = db.query(SOSRequest).filter(SOSRequest.id == sos_id, SOSRequest.user_id == user_id).with_for_update().first()
                if row is None:
                    return None
                if row.status == "RESOLVED":
                    raise HTTPException(status_code=409, detail="SOS_ALREADY_RESOLVED")
                row.notes = request.notes
                if "contact_phone" in request.model_fields_set:
                    if request.contact_phone != row.contact_phone:
                        row.contact_phone_verified = False
                    row.contact_phone = request.contact_phone
                telemetry = json.loads(row.recorded_telemetry_json or "{}")
                telemetry.update(
                    notes=row.notes,
                    contact_phone=row.contact_phone,
                    contact_phone_verified=bool(row.contact_phone_verified),
                )
                row.recorded_telemetry_json = json.dumps(telemetry)
                # Keep operator transcript consistent with the updated details.
                row.mayday_message = self.generate_mayday_transcript(
                    row.vessel_name,
                    row.registration_no,
                    row.latitude,
                    row.longitude,
                    EmergencyNature(row.emergency_nature),
                    row.crew_count,
                    row.notes,
                    accuracy_m=row.accuracy_m,
                )
                return self._from_db(row)
        except HTTPException:
            raise
        except Exception as e:
            logger.warning("SOS details update failed: %s", type(e).__name__)
            raise HTTPException(status_code=503, detail="SOS_STORAGE_UNAVAILABLE") from e

    def get_active_sos(self) -> List[SOSBroadcastResponse]:
        """Returns active distress broadcasts."""
        records = dict(self._active_sos_records)
        try:
            from app.db.session import get_db_context
            from app.repositories import EmergencyRepository
            with get_db_context() as db:
                for row in EmergencyRepository.list_active_sos(db):
                    records[row.id] = self._from_db(row)
        except Exception as e:
            from fastapi import HTTPException
            raise HTTPException(status_code=503, detail="SOS_STORAGE_UNAVAILABLE")
        return list(records.values())

    def update_status(self, sos_id: str, new_status: str) -> Optional[SOSBroadcastResponse]:
        result = self._active_sos_records.get(sos_id)
        if result:
            result.status = new_status
            if new_status == "RESOLVED": self._active_sos_records.pop(sos_id, None)
        try:
            from app.db.session import get_db_context
            from app.db.models import SOSRequest
            with get_db_context() as db:
                row = db.query(SOSRequest).filter(SOSRequest.id == sos_id).first()
                if row:
                    row.status = new_status
                    if new_status == "RESOLVED": row.resolved_at = datetime.now(timezone.utc)
                    return self._from_db(row)
        except Exception as e:
            from fastapi import HTTPException
            raise HTTPException(status_code=503, detail="SOS_STORAGE_UNAVAILABLE")
        return result

    def _from_db(self, row) -> SOSBroadcastResponse:
        import json
        ts = row.created_at
        ts_utc = ts.astimezone(timezone.utc) if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)
        telemetry = json.loads(row.recorded_telemetry_json or "{}")
        telemetry.setdefault("lat", row.latitude)
        telemetry.setdefault("lon", row.longitude)
        if row.accuracy_m is not None:
            telemetry.setdefault("accuracy_m", row.accuracy_m)
        if row.reporter_name:
            telemetry.setdefault("reporter_name", row.reporter_name)
        if row.contact_phone:
            telemetry.setdefault("contact_phone", row.contact_phone)
        telemetry.setdefault("contact_phone_verified", bool(getattr(row, "contact_phone_verified", False)))
        if row.location_timestamp is not None:
            loc_ts = row.location_timestamp
            loc_utc = loc_ts.astimezone(timezone.utc) if loc_ts.tzinfo is not None else loc_ts.replace(tzinfo=timezone.utc)
            telemetry.setdefault("location_timestamp", loc_utc.isoformat())
        else:
            telemetry.setdefault("location_timestamp", ts_utc.isoformat())
        return SOSBroadcastResponse(
            sos_id=row.id,
            status=row.status,
            broadcast_timestamp=ts_utc.isoformat(),
            assigned_mrcc=row.assigned_mrcc,
            mayday_message=row.mayday_message,
            emergency_hotlines=json.loads(row.emergency_hotlines_json or "[]"),
            recorded_telemetry=telemetry,
        )


emergency_service = EmergencyService()
