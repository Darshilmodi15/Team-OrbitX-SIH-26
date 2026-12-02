"""Chat resolves intent first and explains only canonical snapshot evidence."""
import re
from time import perf_counter
from datetime import datetime, timezone
from fastapi import HTTPException
from app.models.agent_models import EvidenceBundle
from app.services.bhashini import bhashini_service, SUPPORTED_LANGUAGES
from app.services.dialogue_synthesizer import DialogueSynthesizer
from app.services.planner import ExecutionPlan, ExecutionTask
from app.services.temporal import IST, resolve_query_time
from app.services.marine_snapshot_service import marine_snapshot_service, request_time, stamp
from app.services.place_mismatch import detect_other_place, format_place_mismatch_message
from app.services.chat_misuse import evaluate_and_record_chat_misuse
from app.agents.intent_agent import _fallback_intent


def simple_conversation(text):
    return bool(re.fullmatch(r"(?:hello|hi|hey|thanks|thank you|good morning|good evening|namaste|namaskar|નમસ્તે|નમસ્કાર|હેલો|આભાર|नमस्ते|नमस्कार|धन्यवाद)[!.?\s]*", text.strip(), re.I))


def is_about_matsya_query(english_text: str) -> bool:
    """Detect static product/contact/policy/limitation questions answered from About Matsya."""
    q = (english_text or "").strip()
    if not q:
        return False
    # If the user is also asking about live weather/sea/fishing conditions, keep marine routing.
    if re.search(r"\b(wave|wind|weather|swell|tide|sst|pfz|fish(?:ing)?|safe to go|sea state|storm|cyclone)\b", q, re.I):
        return False
    return bool(
        re.search(
            r"\b("
            r"support\s*(?:email|mail|contact|address)|contact\s*(?:matsya|support|us|you|email)|"
            r"help\s*email|email\s*(?:address|for\s*(?:matsya|support))|"
            r"privacy\s*policy|terms\s*(?:of\s*(?:service|use)|and\s*conditions)|"
            r"what\s+is\s+matsya|about\s+matsya|who\s+(?:are\s+you|is\s+sagar\s+mitra|is\s+nakhuda)|"
            r"what\s+(?:can(?:'t|not)|can)\s+matsya\s+(?:do|not\s+do)|"
            r"does\s+matsya\s+dispatch|can\s+matsya\s+dispatch|"
            r"emergency\s*(?:number|numbers|helpline|contact)|coast\s*guard\s*number"
            r")\b",
            q,
            re.I,
        )
    )


def process_snapshot_chat(request, user, db, provider, history, background_tasks=None):
    trace = []
    started = perf_counter()
    def event(stage, provider_name, status="complete", detail=None):
        nonlocal started
        now = perf_counter()
        trace.append({"stage":stage, "provider":provider_name, "status":status,
            "latency_ms":round((now-started)*1000, 1),
            "timestamp":datetime.now(timezone.utc).isoformat(), "detail":detail})
        started = now
    decision = bhashini_service.determine_query_language(text=request.message,
        requested_lang=request.language or "auto", session_id=request.session_id)
    event("Language selection", "Matsya language layer", detail=decision.response_language)
    english = decision.english_normalized_query or request.message

    # Part H4: Polite misuse refusal, cooldown on repeated flags, admin logging, and 3-in-24h warning
    misuse = evaluate_and_record_chat_misuse(
        db,
        user=user,
        raw_message=request.message,
        english_message=english,
        conversation_id=request.session_id,
        language=decision.response_language,
        background_tasks=background_tasks,
    )
    if misuse.flagged:
        if misuse.cooldown_retry_after > 0:
            raise HTTPException(
                status_code=429,
                detail={
                    "code": "CHAT_MISUSE_COOLDOWN",
                    "retry_after_seconds": misuse.cooldown_retry_after,
                    "message": f"Please wait {misuse.cooldown_retry_after} seconds before sending another message.",
                    "misuse_warning": misuse.warning_banner,
                },
                headers={"Retry-After": str(misuse.cooldown_retry_after)},
            )
        event(
            "Safety & misuse check",
            "Matsya safety guard",
            status="complete",
            detail=f"Polite refusal ({misuse.reason})",
        )
        return {
            "language": decision.response_language,
            "language_name": SUPPORTED_LANGUAGES.get(
                decision.response_language, decision.response_language
            ),
            "original_message": request.message,
            "english_query": english,
            "answer": misuse.refusal_text,
            "ai_model": None,
            "ai_fallback_used": False,
            "reasoning": ["Request declined under Matsya acceptable-use guidelines."],
            "sources_used": [],
            "plan": ExecutionPlan(intent="misuse_refusal", tasks=[]),
            "risk_level": None,
            "weather": None,
            "nearest_pfz": None,
            "connectivity_mode": "LIVE",
            "location": None,
            "switch_location": None,
            "misuse_warning": misuse.warning_banner,
            "snapshot_id": None,
            "marine_snapshot": None,
            "intent": "misuse_refusal",
            "data_timestamp": datetime.now(timezone.utc).isoformat(),
            "original_transcript": decision.original_transcript,
            "detected_languages": decision.detected_languages,
            "dominant_language": decision.dominant_language,
            "response_language": decision.response_language,
            "english_normalized_query": english,
            "language_confidence": decision.language_confidence,
            "transcription_provider": decision.transcription_provider,
            "operational_trace": trace,
        }

    general = simple_conversation(request.message) or simple_conversation(english)
    about_matsya = not general and is_about_matsya_query(english)
    intent = "about_matsya" if about_matsya else ("general" if general else _fallback_intent(english).get("intent", "general"))
    definition = bool(re.search(r"\b(?:what (?:does|is)|define|meaning of)\s+(?:(?:a|an|the)\s+)?(?:pfz|sst|eez|imbl|swell|chlorophyll)\b", english, re.I)) and not re.search(r"\b(now|today|tomorrow|near|current|my|here)\b", english, re.I)
    # Unknown follow-ups inherit marine context only when a previous assistant
    # actually used it; greetings, definitions, and static About Matsya queries remain provider independent.
    previous = chat_snapshot_from_history(db, user.id, request.session_id)
    marine = not general and not definition and not about_matsya and (intent != "general" or previous is not None or request.snapshot_id is not None)
    event("Intent routing", "Matsya intent rules", detail=intent)

    # Part E3: If the user asks about a different place than their selected coastal location,
    # answer honestly and offer a structured one-tap location switch rather than mixing places.
    if not general and not definition and not about_matsya:
        from app.db.models import UserLocation

        saved_row = (
            db.query(UserLocation)
            .filter(UserLocation.user_id == user.id, UserLocation.is_coastal.is_(True))
            .order_by(UserLocation.created_at.desc(), UserLocation.id.desc())
            .first()
        )
        if saved_row is not None:
            mismatch = detect_other_place(
                english_query=english,
                raw_message=request.message,
                selected_lat=saved_row.latitude,
                selected_lon=saved_row.longitude,
                selected_label=getattr(request, "location_name", None),
                selected_region=saved_row.coastal_region,
            )
            if mismatch is not None:
                event(
                    "Location scope check",
                    "Matsya location guard",
                    status="complete",
                    detail=f"Selected: {mismatch['selected_place']}; asked: {mismatch['requested_place']}",
                )
                answer_text = format_place_mismatch_message(
                    str(mismatch["selected_place"]),
                    str(mismatch["requested_place"]),
                    decision.response_language,
                )
                return {
                    "language": decision.response_language,
                    "language_name": SUPPORTED_LANGUAGES.get(
                        decision.response_language, decision.response_language
                    ),
                    "original_message": request.message,
                    "english_query": english,
                    "answer": answer_text,
                    "ai_model": None,
                    "ai_fallback_used": False,
                    "reasoning": [
                        f"Selected location is {mismatch['selected_place']}; live data is scoped to the selected place only."
                    ],
                    "sources_used": [],
                    "plan": ExecutionPlan(intent="location_mismatch", tasks=[]),
                    "risk_level": None,
                    "weather": None,
                    "nearest_pfz": None,
                    "connectivity_mode": "LIVE",
                    "location": {
                        "lat": saved_row.latitude,
                        "lon": saved_row.longitude,
                        "name": mismatch["selected_place"],
                    },
                    "switch_location": mismatch,
                    "snapshot_id": None,
                    "marine_snapshot": None,
                    "intent": "location_mismatch",
                    "data_timestamp": datetime.now(timezone.utc).isoformat(),
                    "original_transcript": decision.original_transcript,
                    "detected_languages": decision.detected_languages,
                    "dominant_language": decision.dominant_language,
                    "response_language": decision.response_language,
                    "english_normalized_query": english,
                    "language_confidence": decision.language_confidence,
                    "transcription_provider": decision.transcription_provider,
                    "operational_trace": trace,
                }

    snap = None
    effective_date = request.date or datetime.now(IST).date().isoformat()
    evidence = EvidenceBundle(date=effective_date, connectivity_mode="UNAVAILABLE")
    if marine:
        target = resolve_query_time(text=english, request_date=effective_date)
        explicit = bool(target.time_hint) and target.time_hint != "today"
        try:
            if explicit:
                snap = marine_snapshot_service.resolve(db, user.id, provider, target.target_utc.isoformat())
            elif request.snapshot_id:
                snap = marine_snapshot_service.get_by_id(db, user.id, request.snapshot_id, require_current=True)
                if request.requested_time and request_time(request.requested_time) != stamp(snap.request.requested_time):
                    raise HTTPException(status_code=409, detail="SNAPSHOT_REQUESTED_TIME_MISMATCH")
            else:
                try:
                    snap = marine_snapshot_service.resolve(db, user.id, provider, request.requested_time)
                except HTTPException as exc:
                    if exc.detail != "SAVED_LOCATION_REQUIRED":
                        raise
        except HTTPException as exc:
            if exc.detail != "SAVED_LOCATION_REQUIRED":
                raise
        if snap:
            evidence = marine_snapshot_service.evidence(snap)
    event("Evidence retrieval", ", ".join(snap.provenance["source"]) if snap else "None",
          "complete" if snap else "skipped" if not marine else "unavailable",
          detail="Owned canonical snapshot" if snap else "No local marine evidence used")
    if snap:
        trace.append({"stage":"Risk assessment", "provider":"Matsya risk engine (powered by ORCA)", "status":"snapshot_result",
                      "latency_ms":None, "timestamp":snap.provenance["retrieved_at"], "detail":snap.risk["level"]})
    effective_history = list(history or [])
    if not effective_history and getattr(request, "history", None):
        effective_history = [
            {"role": item.role, "text": item.text}
            for item in request.history[-12:]
            if getattr(item, "text", None)
        ]

    location_title = (f"{snap.location.name}; requested time {snap.request.requested_time}" if snap else
        "Static About Matsya product/contact question. Use only the About Matsya block; no live marine snapshot is needed." if about_matsya else
        "No marine evidence requested for this conversational turn. Do not infer whether the user has a saved location." if general or definition else
        "No marine evidence available. Give general explanations only; ask for a saved location before local advice.")
    answer = DialogueSynthesizer.synthesize_response(user_query=request.message, english_query=english,
        detected_intent=intent, evidence=evidence, location_title=location_title,
        target_lang=decision.response_language, history=effective_history,
        conversation_id=request.session_id)
    event("Response generation", getattr(answer, "model", None) or "Configured language model", detail=decision.response_language)
    result = {"language":decision.response_language, "language_name":SUPPORTED_LANGUAGES.get(decision.response_language, decision.response_language),
        "original_message":request.message, "english_query":english, "answer":str(answer),
        "ai_model":getattr(answer, "model", None), "ai_fallback_used":getattr(answer, "fallback_used", False),
        "reasoning": ["Explained canonical snapshot " + snap.snapshot_id] if snap else ["General conversation; marine providers not requested."],
        "sources_used":snap.provenance["source"] if snap else [],
        "plan":ExecutionPlan(intent=intent, tasks=[ExecutionTask(agent="marine_snapshot_service",action="read_snapshot")] if snap else []),
        "risk_level":snap.risk["level"] if snap else None,
        "weather":evidence.weather.model_dump() if evidence.weather else None,
        "nearest_pfz":[z.model_dump() for z in evidence.pfz_zones] or None,
        "connectivity_mode":evidence.connectivity_mode, "location":snap.location.model_dump() if snap else None,
        "snapshot_id":snap.snapshot_id if snap else None, "marine_snapshot":snap,
        "intent":intent, "data_timestamp":snap.provenance["retrieved_at"] if snap else None,
        "original_transcript":decision.original_transcript, "detected_languages":decision.detected_languages,
        "dominant_language":decision.dominant_language, "response_language":decision.response_language,
        "english_normalized_query":english, "language_confidence":decision.language_confidence,
        "transcription_provider":decision.transcription_provider, "operational_trace":trace}
    return result


def chat_snapshot_from_history(db, user_id, conversation_id):
    from app.db.models import ChatHistory
    import json
    row = db.query(ChatHistory).filter_by(user_id=user_id, conversation_id=conversation_id, role="assistant").order_by(ChatHistory.created_at.desc()).first()
    if not row:
        return None
    try:
        parsed = json.loads(row.sources_used_json or "{}")
    except (ValueError, TypeError):
        return None
    return parsed.get("snapshot_id") if isinstance(parsed, dict) else None
