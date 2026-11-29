import type { LocationInfo } from "./geo";

export interface GpsFix {
  lat: number;
  lon: number;
  accuracyM: number | null;
  speedMps: number | null;
  headingDeg: number | null;
  timestamp: number;
}

export interface FixQuality {
  isLowAccuracy: boolean;
  isStale: boolean;
  ageSeconds: number;
  warnings: string[];
}

export type GeolocationErrorKind =
  | "permission_denied"
  | "position_unavailable"
  | "timeout"
  | "unsupported";

export interface GeolocationErrorInfo {
  kind: GeolocationErrorKind;
  message: string;
}

export interface ResolvedShareTarget {
  source: "gps" | "selected";
  lat: number;
  lon: number;
  accuracyM: number | null;
  speedMps: number | null;
  headingDeg: number | null;
  timestamp: number | null;
  selectedPlaceName?: string;
}

/** Warn when horizontal GPS accuracy radius exceeds 100 metres. */
export const LOW_ACCURACY_THRESHOLD_M = 100;

/** Warn when a GPS fix is older than 2 minutes (120 seconds). */
export const STALE_FIX_THRESHOLD_MS = 120_000;

const COMPASS_POINTS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"] as const;

export function headingToCardinal(deg: number): string {
  const normalized = ((deg % 360) + 360) % 360;
  return COMPASS_POINTS[Math.round(normalized / 45) % 8] ?? "N";
}

/** Format latitude and longitude to 6 decimal places (~0.11 m precision). */
export function formatPreciseCoords(lat: number, lon: number): string {
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return "Location unavailable";
  return `${lat.toFixed(6)}, ${lon.toFixed(6)}`;
}

export function formatPreciseHemisphereCoords(lat: number, lon: number): string {
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return "Location unavailable";
  const ns = lat >= 0 ? "N" : "S";
  const ew = lon >= 0 ? "E" : "W";
  return `${Math.abs(lat).toFixed(6)}° ${ns}, ${Math.abs(lon).toFixed(6)}° ${ew}`;
}

export function formatAccuracyMeters(accuracyM: number | null | undefined): string | null {
  if (typeof accuracyM !== "number" || !Number.isFinite(accuracyM) || accuracyM < 0) {
    return null;
  }
  const rounded = accuracyM >= 10 ? Math.round(accuracyM) : Math.round(accuracyM * 10) / 10;
  return `±${rounded} m`;
}

export function formatSpeedReadout(speedMps: number | null | undefined): string | null {
  if (typeof speedMps !== "number" || !Number.isFinite(speedMps) || speedMps < 0) {
    return null;
  }
  const knots = speedMps * 1.943844;
  const kmh = speedMps * 3.6;
  return `${speedMps.toFixed(1)} m/s (${knots.toFixed(1)} kn · ${kmh.toFixed(1)} km/h)`;
}

export function formatHeadingReadout(headingDeg: number | null | undefined): string | null {
  if (typeof headingDeg !== "number" || !Number.isFinite(headingDeg) || headingDeg < 0) {
    return null;
  }
  const normalized = ((headingDeg % 360) + 360) % 360;
  return `${Math.round(normalized)}° ${headingToCardinal(normalized)}`;
}

export function formatFixTimestamp(timestampMs: number | null | undefined, locale = "en"): string {
  if (typeof timestampMs !== "number" || !Number.isFinite(timestampMs)) return "Unavailable";
  return new Date(timestampMs).toLocaleString(locale);
}

export function formatFixAge(ageSeconds: number): string {
  if (ageSeconds < 15) return "Just now";
  if (ageSeconds < 60) return `${Math.floor(ageSeconds)}s ago`;
  const mins = Math.floor(ageSeconds / 60);
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.floor(mins / 60);
  return `${hours}h ${mins % 60}m ago`;
}

export function buildGoogleMapsUrl(lat: number, lon: number): string {
  return `https://maps.google.com/?q=${lat.toFixed(6)},${lon.toFixed(6)}`;
}

export function evaluateFixQuality(fix: GpsFix, nowMs = Date.now()): FixQuality {
  const ageSeconds = Math.max(0, Math.floor((nowMs - fix.timestamp) / 1000));
  const isLowAccuracy =
    typeof fix.accuracyM === "number" &&
    Number.isFinite(fix.accuracyM) &&
    fix.accuracyM > LOW_ACCURACY_THRESHOLD_M;
  const isStale = nowMs - fix.timestamp > STALE_FIX_THRESHOLD_MS;

  const warnings: string[] = [];
  if (isLowAccuracy && fix.accuracyM != null) {
    warnings.push(
      `Low GPS accuracy (±${Math.round(fix.accuracyM)} m). Move outdoors with a clear sky view and refresh GPS for a tighter fix.`,
    );
  }
  if (isStale) {
    const mins = Math.max(1, Math.floor(ageSeconds / 60));
    warnings.push(
      `GPS fix is stale (${mins} min old). Refresh GPS before sharing your location or recording an SOS.`,
    );
  }

  return { isLowAccuracy, isStale, ageSeconds, warnings };
}

export function mapGeolocationError(
  error: { code?: number; message?: string } | null | undefined,
): GeolocationErrorInfo {
  if (!error) {
    return {
      kind: "unsupported",
      message: "Device GPS is not supported in this browser.",
    };
  }
  if (error.code === 1) {
    return {
      kind: "permission_denied",
      message:
        "Location permission was denied. Enable GPS access in your browser site settings to share your exact device position.",
    };
  }
  if (error.code === 2) {
    return {
      kind: "position_unavailable",
      message:
        "GPS position is currently unavailable. Check that device location services are turned on and try outdoors.",
    };
  }
  if (error.code === 3) {
    return {
      kind: "timeout",
      message:
        "GPS timed out while waiting for a high-accuracy fix. Move to open sky and tap Refresh GPS.",
    };
  }
  return {
    kind: "position_unavailable",
    message: error.message || "Could not read a GPS fix from your device.",
  };
}

export function positionToGpsFix(position: GeolocationPosition): GpsFix {
  const { latitude, longitude, accuracy, speed, heading } = position.coords;
  return {
    lat: latitude,
    lon: longitude,
    accuracyM: typeof accuracy === "number" && Number.isFinite(accuracy) ? accuracy : null,
    speedMps: typeof speed === "number" && Number.isFinite(speed) && speed >= 0 ? speed : null,
    headingDeg:
      typeof heading === "number" && Number.isFinite(heading) && heading >= 0 ? heading : null,
    timestamp:
      typeof position.timestamp === "number" && Number.isFinite(position.timestamp)
        ? position.timestamp
        : Date.now(),
  };
}

/**
 * Resolve the coordinates to share or record:
 * When a device GPS fix is available, ALWAYS use the GPS fix (never the selected city centre),
 * while carrying the selected place name separately for context.
 */
export function resolveShareTarget(
  gpsFix: GpsFix | null,
  selectedLocation: LocationInfo | null,
): ResolvedShareTarget | null {
  if (gpsFix && Number.isFinite(gpsFix.lat) && Number.isFinite(gpsFix.lon)) {
    return {
      source: "gps",
      lat: gpsFix.lat,
      lon: gpsFix.lon,
      accuracyM: gpsFix.accuracyM,
      speedMps: gpsFix.speedMps,
      headingDeg: gpsFix.headingDeg,
      timestamp: gpsFix.timestamp,
      selectedPlaceName: selectedLocation?.label,
    };
  }
  if (
    selectedLocation &&
    Number.isFinite(selectedLocation.coords.lat) &&
    Number.isFinite(selectedLocation.coords.lon)
  ) {
    return {
      source: "selected",
      lat: selectedLocation.coords.lat,
      lon: selectedLocation.coords.lon,
      accuracyM: null,
      speedMps: null,
      headingDeg: null,
      timestamp: null,
      selectedPlaceName: selectedLocation.label,
    };
  }
  return null;
}

export function buildLocationSharePayload(options: {
  gpsFix: GpsFix | null;
  selectedLocation: LocationInfo | null;
  locale?: string;
}): {
  target: ResolvedShareTarget;
  mapsUrl: string;
  text: string;
  whatsappUrl: string;
  smsUrl: string;
} | null {
  const target = resolveShareTarget(options.gpsFix, options.selectedLocation);
  if (!target) return null;

  const coords6 = formatPreciseCoords(target.lat, target.lon);
  const mapsUrl = buildGoogleMapsUrl(target.lat, target.lon);
  const lines: string[] = [];

  if (target.source === "gps") {
    lines.push(`Matsya GPS location: ${coords6}`);
    const acc = formatAccuracyMeters(target.accuracyM);
    if (acc) lines.push(`Accuracy: ${acc}`);
    const speed = formatSpeedReadout(target.speedMps);
    if (speed) lines.push(`Speed: ${speed}`);
    const heading = formatHeadingReadout(target.headingDeg);
    if (heading) lines.push(`Heading: ${heading}`);
    if (target.timestamp != null) {
      lines.push(`Time: ${formatFixTimestamp(target.timestamp, options.locale || "en")}`);
    }
    if (target.selectedPlaceName) {
      lines.push(`Selected coastal place: ${target.selectedPlaceName}`);
    }
  } else {
    lines.push(
      `Matsya selected place (not live GPS): ${target.selectedPlaceName || coords6} (${coords6})`,
    );
  }

  lines.push(`Google Maps: ${mapsUrl}`);
  const text = lines.join("\n");

  return {
    target,
    mapsUrl,
    text,
    whatsappUrl: `https://wa.me/?text=${encodeURIComponent(text)}`,
    smsUrl: `sms:?body=${encodeURIComponent(text)}`,
  };
}

export function requestHighAccuracyGpsFix(timeoutMs = 15000): Promise<GpsFix> {
  return new Promise((resolve, reject) => {
    if (typeof navigator === "undefined" || !navigator.geolocation) {
      reject(mapGeolocationError(null));
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (position) => resolve(positionToGpsFix(position)),
      (err) => reject(mapGeolocationError(err)),
      {
        enableHighAccuracy: true,
        timeout: timeoutMs,
        maximumAge: 0,
      },
    );
  });
}
