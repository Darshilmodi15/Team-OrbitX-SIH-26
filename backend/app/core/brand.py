"""Single source of truth for Matsya brand constants, domain config, and localized chatbot personas."""
import os
from typing import Dict, Optional

APP_NAME = "Matsya"
ENGINE_NAME = "ORCA"
ENGINE_FULL_NAME = "ORCA - Marine EcOsystem Reasoning with Collaborative Agents"
TAGLINE = "Matsya, powered by ORCA"
POWERED_BY = "powered by ORCA"

DEFAULT_PUBLIC_BASE_URL = "https://matsya.app"
DEFAULT_SUPPORT_EMAIL = "support@matsya.app"

EMERGENCY_NUMBERS: Dict[str, str] = {
    "national_emergency": "112",
    "indian_coast_guard": "1554",
    "coastal_police": "1093",
}

MATSYA_LIMITATIONS = (
    "Matsya does NOT dispatch rescue boats, Coast Guard, police, or ambulances; SOS logs details for coastal officers, so call 112 or Indian Coast Guard 1554 directly in an emergency.",
    "Matsya is NOT an official government weather warning or navigation clearance service; always check official IMD, INCOIS, and local harbour advisories.",
    "Matsya in a web browser cannot continuously track GPS when the phone screen is locked or the browser is closed.",
    "Matsya answers local sea and weather questions only from the selected place's live data snapshot and never invents readings or contact details.",
)

DEMO_FISHERMAN_EMAIL = "fisherman@matsya.app"
DEMO_OFFICER_EMAIL = "officer@matsya.app"
DEMO_ADMIN_EMAIL = "admin@matsya.app"


def get_public_base_url() -> str:
    """Return configured public base URL (defaults to https://matsya.app)."""
    raw = os.getenv("PUBLIC_BASE_URL", "").strip().strip('"').strip("'").rstrip("/")
    return raw or DEFAULT_PUBLIC_BASE_URL


def get_support_email() -> str:
    """Single config source for Matsya's public support email (defaults to support@matsya.app)."""
    raw = (os.getenv("SUPPORT_EMAIL") or os.getenv("EMAIL_REPLY_TO") or "").strip().strip('"').strip("'")
    if raw and "@" in raw and not any(ch.isspace() for ch in raw):
        return raw
    return DEFAULT_SUPPORT_EMAIL


DEFAULT_ASSISTANT_PERSONA: Dict[str, str] = {
    "latin": "Sagar Mitra",
    "native": "सागर मित्र",
    "display": "Sagar Mitra",
    "prompt_name": "Sagar Mitra",
}

# Localized chatbot persona names keyed strictly by user preferred_language (pending native-speaker review).
ASSISTANT_PERSONAS: Dict[str, Dict[str, str]] = {
    "gu": {
        "latin": "Nakhuda",
        "native": "નાખુદા",
        "display": "નાખુદા",
        "prompt_name": "Nakhuda (નાખુદા)",
    },
    "mr": {
        "latin": "Daryasarang",
        "native": "दर्यासारंग",
        "display": "दर्यासारंग",
        "prompt_name": "Daryasarang (दर्यासारंग)",
    },
    "kn": {
        "latin": "Ambiga",
        "native": "ಅಂಬಿಗ",
        "display": "ಅಂಬಿಗ",
        "prompt_name": "Ambiga (ಅಂಬಿಗ)",
    },
    "ml": {
        "latin": "Kappithan",
        "native": "കപ്പിത്താൻ",
        "display": "കപ്പിത്താൻ",
        "prompt_name": "Kappithan (കപ്പിത്താൻ)",
    },
    "ta": {
        "latin": "Kadal Thunai",
        "native": "கடல் துணை",
        "display": "கடல் துணை",
        "prompt_name": "Kadal Thunai (கடல் துணை)",
    },
    "bn": {
        "latin": "Majhi",
        "native": "মাঝি",
        "display": "মাঝি",
        "prompt_name": "Majhi (মাঝি)",
    },
    "or": {
        "latin": "Majhi",
        "native": "ମାଝି",
        "display": "ମାଝି",
        "prompt_name": "Majhi (ମାଝି)",
    },
    "hi": {
        "latin": "Sagar Mitra",
        "native": "सागर मित्र",
        "display": "सागर मित्र",
        "prompt_name": "Sagar Mitra (सागर मित्र)",
    },
    "te": {
        "latin": "Sagar Mitra",
        "native": "सागर मित्र",
        "display": "Sagar Mitra",
        "prompt_name": "Sagar Mitra",
    },
    "en": {
        "latin": "Sagar Mitra",
        "native": "सागर मित्र",
        "display": "Sagar Mitra",
        "prompt_name": "Sagar Mitra",
    },
    "pa": {
        "latin": "Sagar Mitra",
        "native": "सागर मित्र",
        "display": "Sagar Mitra",
        "prompt_name": "Sagar Mitra",
    },
}


def get_assistant_persona(language: Optional[str]) -> Dict[str, str]:
    """Resolve the localized chatbot persona for a language code, falling back to Sagar Mitra."""
    if not language:
        return dict(DEFAULT_ASSISTANT_PERSONA)
    normalized = language.strip().lower().split("-")[0].split("_")[0]
    return dict(ASSISTANT_PERSONAS.get(normalized, DEFAULT_ASSISTANT_PERSONA))


def get_about_matsya_facts(language: Optional[str] = "en") -> Dict[str, object]:
    """Return static About Matsya facts from a single config source (separate from live snapshots)."""
    base_url = get_public_base_url()
    persona = get_assistant_persona(language)
    return {
        "product_name": APP_NAME,
        "engine_name": ENGINE_NAME,
        "assistant_name": persona["prompt_name"],
        "assistant_names_by_language": {
            code: p["prompt_name"] for code, p in ASSISTANT_PERSONAS.items()
        },
        "support_email": get_support_email(),
        "emergency_numbers": dict(EMERGENCY_NUMBERS),
        "privacy_url": f"{base_url}/privacy",
        "terms_url": f"{base_url}/terms",
        "cannot_do": list(MATSYA_LIMITATIONS),
    }


def build_about_matsya_block(language: Optional[str] = "en", *, snapshot_token_mode: bool = False) -> str:
    """Render the static About Matsya prompt block, strictly separated from live environmental snapshots."""
    facts = get_about_matsya_facts(language)
    lang_names = ", ".join(
        f"{code}={name}" for code, name in facts["assistant_names_by_language"].items()  # type: ignore[union-attr]
    )
    if snapshot_token_mode:
        emergency_line = (
            "Emergency numbers: National Emergency [[contacts.emergency]], "
            "Indian Coast Guard [[contacts.coast_guard]], Coastal Police [[contacts.coastal_police]] "
            "(always emit these exact tokens for emergency numbers in this turn)."
        )
    else:
        nums = facts["emergency_numbers"]  # type: ignore[index]
        emergency_line = (
            f"Emergency numbers: National Emergency {nums['national_emergency']}, "
            f"Indian Coast Guard {nums['indian_coast_guard']}, Coastal Police {nums['coastal_police']}."
        )
    limits = "\n".join(f"  * {item}" for item in facts["cannot_do"])  # type: ignore[union-attr]
    return (
        "ABOUT MATSYA (STATIC PRODUCT FACTS — SEPARATE FROM LIVE DATA SNAPSHOT):\n"
        f"- Product: {facts['product_name']} (powered by {facts['engine_name']})\n"
        f"- Assistant name for this language: {facts['assistant_name']}\n"
        f"- Assistant names across languages: {lang_names}\n"
        f"- Support email: {facts['support_email']}\n"
        f"- {emergency_line}\n"
        f"- Privacy Policy: {facts['privacy_url']}\n"
        f"- Terms of Service: {facts['terms_url']}\n"
        "- What Matsya cannot do:\n"
        f"{limits}\n"
        "- STRICT CONTACT DETAILS RULE: For support email, emergency numbers, legal links, and product capabilities, "
        "use ONLY the facts in this About Matsya block. NEVER invent, guess, or alter any contact detail, phone number, email address, or URL."
    )
