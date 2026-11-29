const STRIP_RE = /[\s().-]+/g;
const INDIAN_LOCAL_RE = /^[6-9]\d{9}$/;
const E164_RE = /^\+[1-9]\d{6,14}$/;

export const PHONE_VALIDATION_MESSAGE =
  "Enter a valid Indian mobile number (+91 followed by 10 digits) or an international number with country code (e.g. +447911123456).";

export const PHONE_CONSENT_TEXT =
  "We ask for your mobile number so you can be contacted in an emergency; it is shared with maritime authorities only if you record an SOS.";

/**
 * Validates and normalizes Indian (+91 + 10 digits) or international E.164 phone numbers.
 * Returns normalized E.164 (e.g. "+919876543210") or null if invalid.
 */
export function normalizePhoneNumber(raw: string): string | null {
  const cleaned = raw.trim().replace(STRIP_RE, "");
  if (!cleaned) return null;

  const normalized = cleaned.startsWith("00") ? `+${cleaned.slice(2)}` : cleaned;

  if (normalized.startsWith("+91")) {
    const local = normalized.slice(3);
    return INDIAN_LOCAL_RE.test(local) ? `+91${local}` : null;
  }

  if (normalized.startsWith("+")) {
    return E164_RE.test(normalized) ? normalized : null;
  }

  if (/^\d+$/.test(normalized)) {
    if (normalized.length === 10 && INDIAN_LOCAL_RE.test(normalized)) {
      return `+91${normalized}`;
    }
    if (normalized.length === 11 && normalized.startsWith("0") && INDIAN_LOCAL_RE.test(normalized.slice(1))) {
      return `+91${normalized.slice(1)}`;
    }
    if (normalized.length === 12 && normalized.startsWith("91") && INDIAN_LOCAL_RE.test(normalized.slice(2))) {
      return `+91${normalized.slice(2)}`;
    }
  }

  return null;
}
