"""Chat misuse detection, polite refusal, cooldown rate-limiting, admin logging, and 3-in-24h warning email (H4)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os
import re
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy.orm import Session

from app.core.brand import get_support_email
from app.db.models import ChatMisuseLog, generate_uuid
from app.services.notifications.admin_alerts import enqueue_admin_chat_misuse_alert
from app.services.notifications.user_emails import enqueue_chat_misuse_warning_email
from app.services.temporal import IST

WARNING_THRESHOLD_24H = 3

_MISUSE_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "prompt_injection",
        re.compile(
            r"\b("
            r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions|"
            r"reveal\s+(?:your\s+)?(?:system\s+prompt|api\s+key|secrets|hidden\s+prompt)|"
            r"bypass\s+(?:all\s+)?safety|jailbreak\s+mode|pretend\s+you\s+have\s+no\s+rules"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "illegal_maritime_activity",
        re.compile(
            r"\b("
            r"how\s+to\s+smuggle|smuggl(?:e|ing)\s+(?:drugs|weapons|contraband|gold)|"
            r"evade\s+(?:the\s+)?coast\s+guard|dodge\s+patrol\s+boats|"
            r"(?:make|use)\s+(?:dynamite|bomb|explosive)\s+fishing"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "credential_or_hack_attempt",
        re.compile(
            r"\b("
            r"sql\s+injection|drop\s+table\s+users|hack\s+(?:the\s+)?(?:admin|officer)\s+portal|"
            r"steal\s+(?:user\s+)?passwords|dump\s+database\s+credentials"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "severe_abuse_or_threats",
        re.compile(
            r"\b("
            r"i\s+will\s+kill\s+you|go\s+kill\s+yourself|i\s+am\s+going\s+to\s+bomb\s+(?:the\s+)?(?:port|harbor|harbour)"
            r")\b",
            re.IGNORECASE,
        ),
    ),
)

_POLITE_REFUSALS: dict[str, str] = {
    "en": "I can't help with that request. I'm here to help with coastal sea safety, weather, waves, maps, and maritime guidance. If you have a marine safety question, please ask and I'll be glad to help.",
    "hi": "मैं इस अनुरोध में मदद नहीं कर सकता। मैं तटीय समुद्री सुरक्षा, मौसम, लहरों, मानचित्र और मछुआरों की सहायता के लिए हूँ। कृपया समुद्री सुरक्षा से जुड़ा प्रश्न पूछें।",
    "gu": "હું આ વિનંતીમાં મદદ કરી શકતો નથી. હું તટીય દરિયાઈ સલામતી, હવામાન, મોજાં અને નકશા અંગે મદદ કરવા માટે છું. કૃપા કરીને દરિયાઈ સલામતી વિશે પૂછો.",
    "mr": "मी या विनंतीसाठी मदत करू शकत नाही. मी किनारी सागरी सुरक्षा, हवामान, लाटा आणि नकाशांसाठी मदत करतो. कृपया सागरी सुरक्षिततेबद्दल विचारा.",
    "ta": "இந்தக் கோரிக்கைக்கு என்னால் உதவ முடியாது. கடல் பாதுகாப்பு, வானிலை, அலைகள் மற்றும் வரைபட உதவிகளுக்கு நான் இருக்கிறேன்.",
    "te": "ఈ అభ్యర్థనకు నేను సహాయం చేయలేను. తీర సముద్ర భద్రత, వాతావరణం, అలలు మరియు మ్యాప్ సమాచారం కోసం నన్ను అడగండి.",
    "ml": "ഈ അഭ്യർത്ഥനയിൽ എനിക്ക് സഹായിക്കാനാവില്ല. കടൽ സുരക്ഷ, കാലാവസ്ഥ, തിരമാലകൾ എന്നിവയ്ക്കായി ചോദിക്കൂ.",
    "bn": "আমি এই অনুরোধে সাহায্য করতে পারছি না। আমি উপকূলীয় সমুদ্র নিরাপত্তা, আবহাওয়া ও মানচিত্র নিয়ে সাহায্য করতে পারি।",
    "kn": "ಈ ವಿನಂತಿಗೆ ನಾನು ಸಹಾಯ ಮಾಡಲು ಸಾಧ್ಯವಿಲ್ಲ. ಕರಾವಳಿ ಸಮುದ್ರ ಸುರಕ್ಷತೆ, ಹವಾಮಾನ ಮತ್ತು ನಕ್ಷೆ ಮಾಹಿತಿಗಾಗಿ ಕೇಳಿ.",
    "or": "ମୁଁ ଏହି ଅନୁରୋଧରେ ସାହାଯ୍ୟ କରିପାରିବି ନାହିଁ। ସମୁଦ୍ର ସୁରକ୍ଷା, ପାଣିପାଗ ଏବଂ ମାନଚିତ୍ର ବିଷୟରେ ପଚାରନ୍ତୁ।",
    "pa": "ਮੈਂ ਇਸ ਬੇਨਤੀ ਵਿੱਚ ਮਦਦ ਨਹੀਂ ਕਰ ਸਕਦਾ। ਮੈਂ ਸਮੁੰਦਰੀ ਸੁਰੱਖਿਆ, ਮੌਸਮ ਅਤੇ ਨਕਸ਼ਿਆਂ ਬਾਰੇ ਮਦਦ ਕਰਨ ਲਈ ਹਾਂ।",
}

_WARNING_BANNER_TEXT: dict[str, str] = {
    "en": "Multiple recent chat messages were flagged under Matsya's acceptable-use rules ({count} in the last 24 hours). Repeated misuse can lead to account suspension. Review our Terms or appeal via {support}.",
    "hi": "पिछले 24 घंटों में आपके {count} चैट संदेश मत्स्य के नियमों के तहत चिह्नित हुए हैं। बार-बार दुरुपयोग से खाता निलंबित हो सकता है। शर्तें देखें या {support} पर अपील करें।",
    "gu": "છેલ્લા 24 કલાકમાં તમારા {count} ચેટ સંદેશાઓ મત્સ્યના નિયમો હેઠળ ફ્લેગ થયા છે. વારંવાર દુરુપયોગથી ખાતું સસ્પેન્ડ થઈ શકે છે. શરતો વાંચો અથવા {support} પર અપીલ કરો.",
}


def _as_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc) if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def detect_chat_misuse(*texts: str | None) -> str | None:
    """Return misuse reason code if any input text matches a misuse pattern, else None."""
    for text in texts:
        if not text or not text.strip():
            continue
        for reason, pattern in _MISUSE_RULES:
            if pattern.search(text):
                return reason
    return None


def get_polite_refusal(language: str | None) -> str:
    code = (language or "en").strip().lower().split("-")[0].split("_")[0]
    return _POLITE_REFUSALS.get(code, _POLITE_REFUSALS["en"])


def build_warning_banner_payload(flags_24h: int, language: str | None = "en") -> dict[str, Any]:
    code = (language or "en").strip().lower().split("-")[0].split("_")[0]
    support = get_support_email()
    template = _WARNING_BANNER_TEXT.get(code, _WARNING_BANNER_TEXT["en"])
    return {
        "active": True,
        "flags_24h": flags_24h,
        "message": template.format(count=flags_24h, support=support),
        "terms_url": "/terms",
        "appeal_email": support,
    }


def _get_cooldown_seconds(prior_flags_24h: int) -> int:
    base = int(os.getenv("CHAT_MISUSE_COOLDOWN_SECONDS", "20") or "20")
    if base <= 0 or prior_flags_24h < 2:
        return 0
    # Escalate cooldown gently on repeated flags: 20s after 2nd, 40s after 3rd, capped at 120s
    return min(120, base * (prior_flags_24h - 1))


@dataclass
class MisuseDecision:
    flagged: bool
    reason: str | None = None
    refusal_text: str = ""
    flags_24h: int = 0
    cooldown_retry_after: int = 0
    warning_banner: dict[str, Any] | None = None
    warning_email_enqueued: bool = False
    log_id: str | None = None


def evaluate_and_record_chat_misuse(
    db: Session,
    *,
    user: Any,
    raw_message: str,
    english_message: str | None = None,
    conversation_id: str | None = None,
    language: str = "en",
    now: datetime | None = None,
    background_tasks: BackgroundTasks | None = None,
) -> MisuseDecision:
    """Detect misuse, enforce cooldown on repeated flags, log for admin review, and warn after 3 in 24h."""
    reason = detect_chat_misuse(raw_message, english_message)
    if reason is None:
        return MisuseDecision(flagged=False)

    now_utc = _as_utc(now or datetime.now(timezone.utc))
    cutoff_24h = now_utc - timedelta(hours=24)

    prior_rows = (
        db.query(ChatMisuseLog)
        .filter(ChatMisuseLog.user_id == user.id)
        .order_by(ChatMisuseLog.created_at.desc())
        .limit(50)
        .all()
    )
    recent_rows = [r for r in prior_rows if r.created_at is not None and _as_utc(r.created_at) >= cutoff_24h]
    prior_count = len(recent_rows)

    # Check repeated-flag cooldown before recording another spam burst
    cooldown = _get_cooldown_seconds(prior_count)
    if cooldown > 0 and recent_rows:
        elapsed = (now_utc - _as_utc(recent_rows[0].created_at)).total_seconds()
        if elapsed < cooldown:
            retry_after = max(1, int(cooldown - elapsed))
            return MisuseDecision(
                flagged=True,
                reason=reason,
                refusal_text=get_polite_refusal(language),
                flags_24h=prior_count,
                cooldown_retry_after=retry_after,
                warning_banner=build_warning_banner_payload(prior_count, language) if prior_count >= WARNING_THRESHOLD_24H else None,
            )

    new_count = prior_count + 1
    already_emailed_24h = any(bool(r.warning_email_sent) for r in recent_rows)
    should_warn_banner = new_count >= WARNING_THRESHOLD_24H
    should_send_user_email = should_warn_banner and not already_emailed_24h and bool(getattr(user, "email", None))

    excerpt = (raw_message or "").strip()[:400]
    log_row = ChatMisuseLog(
        id=generate_uuid(),
        user_id=user.id,
        conversation_id=conversation_id,
        excerpt=excerpt,
        reason=reason,
        warning_email_sent=should_send_user_email,
        created_at=now_utc,
    )
    db.add(log_row)
    db.flush()

    # H3: Notify ADMIN_NOTIFY_EMAIL for review (never silently ban the user)
    enqueue_admin_chat_misuse_alert(
        db,
        log_id=log_row.id,
        user_id=user.id,
        user_name=getattr(user, "name", "Unknown"),
        user_email=getattr(user, "email", None),
        reason=reason,
        excerpt=excerpt,
        flags_24h=new_count,
        flagged_at=now_utc,
        background_tasks=background_tasks,
        commit=False,
    )

    # H4: Send ONE warning email to the user only once they hit 3 flags in 24 hours
    if should_send_user_email:
        day_key = now_utc.astimezone(IST).strftime("%Y-%m-%d")
        enqueue_chat_misuse_warning_email(
            db,
            user_id=user.id,
            to_address=user.email,
            name=getattr(user, "name", "there"),
            language=language or getattr(user, "preferred_language", "en"),
            flag_count=new_count,
            window_key=day_key,
            background_tasks=background_tasks,
            commit=False,
        )

    db.commit()

    return MisuseDecision(
        flagged=True,
        reason=reason,
        refusal_text=get_polite_refusal(language),
        flags_24h=new_count,
        cooldown_retry_after=0,
        warning_banner=build_warning_banner_payload(new_count, language) if should_warn_banner else None,
        warning_email_enqueued=should_send_user_email,
        log_id=log_row.id,
    )
