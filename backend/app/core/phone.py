"""Phone number validation and E.164 normalization for Matsya accounts.

Leaf module with zero internal app imports so Pydantic models, repositories,
and auth services can all import it safely without circular dependencies.

Rules:
- Indian numbers: +91 followed by 10 digits starting with 6-9 (also normalizes bare 10 digits,
  leading 0 + 10 digits, 91 + 10 digits, and 0091 + 10 digits to +91XXXXXXXXXX).
- International numbers: E.164 format (+[country code][subscriber], 7 to 15 digits total).
"""
import re
from typing import List

_STRIP_RE = re.compile(r"[\s().-]+")
_INDIAN_LOCAL_RE = re.compile(r"^[6-9]\d{9}$")
_E164_RE = re.compile(r"^\+[1-9]\d{6,14}$")

PHONE_VALIDATION_ERROR = (
    "Enter a valid Indian mobile number (+91 followed by 10 digits) or an international "
    "number with country code (e.g. +447911123456)."
)


def normalize_phone_number(raw: str) -> str:
    """Validate and normalize a phone number into E.164 format (e.g. +919876543210)."""
    if not isinstance(raw, str):
        raise ValueError(PHONE_VALIDATION_ERROR)

    cleaned = _STRIP_RE.sub("", raw.strip())
    if not cleaned:
        raise ValueError("Mobile number is required.")

    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]

    # Explicit Indian +91 prefix: require exact 10-digit Indian mobile number starting with 6-9.
    if cleaned.startswith("+91"):
        local = cleaned[3:]
        if _INDIAN_LOCAL_RE.match(local):
            return f"+91{local}"
        raise ValueError(PHONE_VALIDATION_ERROR)

    # Other international E.164 numbers
    if cleaned.startswith("+"):
        if _E164_RE.match(cleaned):
            return cleaned
        raise ValueError(PHONE_VALIDATION_ERROR)

    # Bare digits: accept common Indian input forms (10 digits, 0 + 10 digits, 91 + 10 digits)
    if cleaned.isdigit():
        if len(cleaned) == 10 and _INDIAN_LOCAL_RE.match(cleaned):
            return f"+91{cleaned}"
        if len(cleaned) == 11 and cleaned.startswith("0") and _INDIAN_LOCAL_RE.match(cleaned[1:]):
            return f"+91{cleaned[1:]}"
        if len(cleaned) == 12 and cleaned.startswith("91") and _INDIAN_LOCAL_RE.match(cleaned[2:]):
            return f"+91{cleaned[2:]}"

    raise ValueError(PHONE_VALIDATION_ERROR)


def phone_lookup_variants(raw: str) -> List[str]:
    """Return candidate DB lookup forms so legacy bare 10-digit rows and E.164 rows both match."""
    stripped = raw.strip()
    if not stripped:
        return []
    variants: List[str] = [stripped]
    compact = _STRIP_RE.sub("", stripped)
    if compact and compact not in variants:
        variants.append(compact)
    try:
        normalized = normalize_phone_number(stripped)
    except ValueError:
        return variants
    if normalized not in variants:
        variants.insert(0, normalized)
    if normalized.startswith("+91") and len(normalized) == 13:
        bare10 = normalized[3:]
        if bare10 not in variants:
            variants.append(bare10)
    return variants
