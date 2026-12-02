import type { Coords } from "./geo";
import { API_BASE_URL } from "@/services/api";
import type { Alert, ForecastPoint, MarineBundle, MarineSnapshot, MarineTide, SafetyLevel } from "./types";

/**
 * Marine + weather data. The app prefers the Matsya FastAPI backend because it
 * can layer INCOIS, hazard, geofence, and tide evidence. Open-Meteo remains as
 * the direct public fallback when the frontend is running without the backend.
 */

const MARINE_URL = "https://marine-api.open-meteo.com/v1/marine";
const WEATHER_URL = "https://api.open-meteo.com/v1/forecast";

function nearestHourIndex(times: string[]): number {
  const now = Date.now();
  let best = 0;
  let bestDiff = Infinity;
  times.forEach((t, i) => {
    const diff = Math.abs(new Date(t).getTime() - now);
    if (diff < bestDiff) {
      bestDiff = diff;
      best = i;
    }
  });
  return best;
}

export function safetyFrom(waveM: number | null, windKmh: number | null, visKm?: number | null): SafetyLevel {
  if ((waveM != null && waveM >= 4) || (windKmh != null && windKmh >= 62)) return "emergency";
  if ((waveM != null && waveM >= 2.5) || (windKmh != null && windKmh >= 40) || (visKm != null && visKm < 1)) return "dangerous";
  if ((waveM != null && waveM >= 1.5) || (windKmh != null && windKmh >= 25) || (visKm != null && visKm < 4)) return "caution";
  if (waveM != null && waveM > 0 && windKmh != null && windKmh > 0) return "safe";
  return "unknown";
}

type Hourly<T> = Record<string, T>;

type BackendWeather = Record<string, unknown> & {
  forecast?: string | null;
  wave_height_m?: number | null;
  wave_period_s?: number | null;
  sea_surface_temperature_c?: number | null;
  temperature_c?: number | null;
  wind_speed_kmh?: number | null;
  wind_direction_deg?: number | null;
  visibility_km?: number | null;
  forecast_time?: string | null;
  retrieval_time?: string | null;
  issued_at?: string | null;
  forecast_valid_at?: string | null;
  retrieved_at?: string | null;
  target_period?: string | null;
  source?: string | null;
  forecast_horizon?: Array<Record<string, unknown>>;
};

type BackendForecast = {
  forecast_horizon?: Array<Record<string, unknown>>;
  source?: string | null;
};

type BackendAlerts = {
  alerts?: Array<Record<string, unknown>>;
};

type BackendTide = Record<string, unknown> & {
  high_tide_time?: string | null;
  high_tide_height_m?: number | null;
  low_tide_time?: string | null;
  low_tide_height_m?: number | null;
  secondary_high_tide_time?: string | null;
  secondary_high_tide_height_m?: number | null;
  tidal_phase?: string | null;
  tidal_range_m?: number | null;
  source?: string | null;
};

function asNumber(value: unknown): number | null {
  if (typeof value !== "number") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

function firstNumber(...values: unknown[]): number | null {
  for (const value of values) {
    const n = asNumber(value);
    if (n != null) return n;
  }
  return null;
}

function sourceList(...sources: unknown[]): string[] {
  const out = new Set<string>();
  sources.forEach((source) => {
    if (Array.isArray(source)) {
      source.forEach((item) => item && out.add(String(item)));
      return;
    }
    if (typeof source === "string") {
      source
        .split(";")
        .map((item) => item.trim())
        .filter(Boolean)
        .forEach((item) => out.add(item));
    }
  });
  return Array.from(out);
}

function riskToSafety(value: unknown): SafetyLevel | null {
  const risk = String(value ?? "").toLowerCase();
  if (!risk) return null;
  if (risk.includes("emergency") || risk.includes("critical")) return "emergency";
  if (risk.includes("unsafe") || risk.includes("danger")) return "dangerous";
  if (risk.includes("caution") || risk.includes("warning") || risk.includes("moderate")) return "caution";
  if (risk.includes("safe") || risk.includes("low")) return "safe";
  if (risk.includes("unknown")) return "unknown";
  return null;
}

function canUseBackendFromThisOrigin(): boolean {
  if (typeof window === "undefined") return true;
  try {
    const api = new URL(API_BASE_URL);
    const pageHost = window.location.hostname;
    const apiIsLocal = api.hostname === "localhost" || api.hostname === "127.0.0.1";
    const pageIsLocal = pageHost === "localhost" || pageHost === "127.0.0.1";
    return !apiIsLocal || pageIsLocal;
  } catch {
    return true;
  }
}

async function apiJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, { signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(15000)]) : AbortSignal.timeout(15000) });
  if (!response.ok) throw new Error(`backend_unavailable_${response.status}`);
  return (await response.json()) as T;
}

export function normalizeBackendCurrent(data: BackendWeather, forecastSource?: string | null, tideSource?: string | null): MarineSnapshot {
  const timestamp = String(data.retrieved_at ?? data.retrieval_time ?? "");
  const validTime = String(data.forecast_valid_at ?? data.forecast_time ?? "");
  const fetchedAt = Date.parse(timestamp);
  return {
    time: validTime,
    waveHeightM: firstNumber(data.wave_height_m),
    wavePeriodS: firstNumber(data.wave_period_s),
    waveDirectionDeg: firstNumber(data.wave_direction_deg),
    windWaveHeightM: firstNumber(data.wind_wave_height_m),
    windWaveDirectionDeg: firstNumber(data.wind_wave_direction_deg),
    windWavePeriodS: firstNumber(data.wind_wave_period_s),
    swellWaveHeightM: firstNumber(data.swell_wave_height_m),
    swellWaveDirectionDeg: firstNumber(data.swell_wave_direction_deg),
    swellWavePeriodS: firstNumber(data.swell_wave_period_s),
    oceanCurrentSpeedKmh: firstNumber(data.ocean_current_speed_kmh),
    oceanCurrentDirectionDeg: firstNumber(data.ocean_current_direction_deg),
    marineForecastValidAt: typeof data.marine_forecast_valid_at === "string" ? data.marine_forecast_valid_at : null,
    weatherForecastValidAt: typeof data.weather_forecast_valid_at === "string" ? data.weather_forecast_valid_at : null,
    supplementalFields: data.supplemental_fields as MarineSnapshot["supplementalFields"],
    measurementKind: typeof data.measurement_kind === "string" ? data.measurement_kind : null,
    sampledMarineCoords: asNumber(data.grid_lat) != null && asNumber(data.grid_lon) != null ? { lat: asNumber(data.grid_lat)!, lon: asNumber(data.grid_lon)! } : null,
    seaTemperatureC: firstNumber(data.sea_surface_temperature_c),
    windSpeedKmh: firstNumber(data.wind_speed_kmh),
    windDirectionDeg: firstNumber(data.wind_direction_deg),
    visibilityKm: firstNumber(data.visibility_km),
    airTemperatureC: firstNumber(data.temperature_c),
    weatherCode: firstNumber(data.weather_code),
    fetchedAt: Number.isFinite(fetchedAt) ? fetchedAt : null,
    sources: sourceList(data.source, forecastSource, tideSource),
    primarySource: typeof data.source === "string" ? data.source : null,
    dataMode: !Number.isFinite(Date.parse(validTime)) ? "unavailable" : data.cache_status === "stale" ? "stale" : ["cached", "hit"].includes(String(data.cache_status)) ? "cached" : ["fresh", "live"].includes(String(data.cache_status)) ? "fresh" : "unavailable",
    issuedAt: data.issued_at ?? null,
    forecastValidAt: data.forecast_valid_at ?? data.forecast_time ?? null,
    retrievedAt: data.retrieved_at ?? data.retrieval_time ?? null,
  };
}

function normalizeBackendForecast(data: BackendForecast | null, current: MarineSnapshot): ForecastPoint[] {
  const horizon = Array.isArray(data?.forecast_horizon) ? data.forecast_horizon : [];
  const baseMs = Date.parse(current.time);
  const baseTime = baseMs;

  if (horizon.length === 0) {
    return [];
  }

  return horizon.slice(0, 24).flatMap((step) => {
    const explicitTime = String(step.time ?? step.forecast_time ?? "");
    const explicitMs = /T.*(?:Z|[+-]\d{2}:\d{2})$/i.test(explicitTime) ? Date.parse(explicitTime) : NaN;
    const hourOffset = firstNumber(step.hour_offset, step.hourOffset);
    if (!Number.isFinite(explicitMs) && (!Number.isFinite(baseTime) || hourOffset == null)) return [];
    const time = Number.isFinite(explicitMs)
      ? new Date(explicitMs).toISOString()
      : new Date(baseTime + hourOffset! * 3600000).toISOString();
    const wave = firstNumber(step.wave_height_m, step.waveHeightM);
    const wind = firstNumber(step.wind_speed_kmh, step.windSpeedKmh);
    const level = riskToSafety(step.risk_level ?? step.level) ?? safetyFrom(wave, wind);

    return { time, waveHeightM: wave, windSpeedKmh: wind, level };
  });
}

function normalizeTide(data: BackendTide | null, _current?: MarineSnapshot): MarineTide | null {
  if (!data || (!data.high_tide_time && !data.low_tide_time)) return null;
  return {
    highTideTime: data.high_tide_time ?? null,
    highTideHeightM: firstNumber(data.high_tide_height_m),
    lowTideTime: data.low_tide_time ?? null,
    lowTideHeightM: firstNumber(data.low_tide_height_m),
    secondaryHighTideTime: data.secondary_high_tide_time ?? null,
    secondaryHighTideHeightM: firstNumber(data.secondary_high_tide_height_m),
    tidalPhase: String(data.tidal_phase ?? ""),
    tidalRangeM: firstNumber(data.tidal_range_m),
    source: String(data.source ?? "INCOIS Operational Tide Network"),
  };
}

function normalizeAlerts(data: BackendAlerts | null): Alert[] {
  const alerts = Array.isArray(data?.alerts) ? data.alerts : [];
  return alerts.map((alert, index) => {
    const severity = String(alert.severity ?? alert.level ?? "").toLowerCase();
    const level: Alert["level"] = severity.includes("critical") || severity.includes("danger")
      ? "danger"
      : severity.includes("warning") || severity.includes("caution")
        ? "warning"
        : "info";
    const source = String(alert.source ?? "Matsya safety engine");
    return {
      id: String(alert.id ?? `backend-alert-${index}`),
      level,
      title: String(alert.title ?? "Marine advisory"),
      body: String(alert.message ?? alert.body ?? alert.description ?? "Review marine conditions before departure."),
      issuedAt: String(alert.timestamp ?? alert.issuedAt ?? ""),
      official: /(incois|imd|coast guard|rsmc|ndma)/i.test(source),
      source,
      area: String(alert.location_desc ?? alert.area ?? ""),
    };
  });
}

async function fetchBackendMarineBundle(c: Coords, signal?: AbortSignal): Promise<MarineBundle> {
  if (!canUseBackendFromThisOrigin()) throw new Error("backend_not_available_from_origin");

  const params = `lat=${c.lat.toFixed(4)}&lon=${c.lon.toFixed(4)}&date=${new Date().toISOString().slice(0, 10)}`;
  const [conditions, forecast, tide, alerts] = await Promise.all([
    apiJson<BackendWeather>(`/api/marine/conditions?${params}`, signal),
    apiJson<BackendForecast>(`/api/marine/forecast?${params}`, signal).catch(() => null),
    apiJson<BackendTide>(`/api/marine/tide?lat=${c.lat.toFixed(4)}&lon=${c.lon.toFixed(4)}`, signal).catch(() => null),
    apiJson<BackendAlerts>(`/api/alerts?${params}`, signal).catch(() => null),
  ]);

  const current = normalizeBackendCurrent(conditions, forecast?.source ?? null, tide?.source ?? null);
  const normalizedTide = normalizeTide(tide, current);
  const forecastPoints = normalizeBackendForecast(forecast, current);

  return {
    current,
    forecast: forecastPoints,
    past: [],
    tide: normalizedTide,
    alerts: normalizeAlerts(alerts),
    connectivityMode: "backend",
  };
}

export async function fetchOpenMeteoMarineBundle(c: Coords, signal?: AbortSignal): Promise<MarineBundle> {
  const common = `latitude=${c.lat.toFixed(3)}&longitude=${c.lon.toFixed(3)}&timezone=UTC&past_days=1&forecast_days=5`;
  const marineFields = "wave_height,wave_direction,wave_period,sea_surface_temperature,wind_wave_height,wind_wave_direction,wind_wave_period,swell_wave_height,swell_wave_direction,swell_wave_period,ocean_current_velocity,ocean_current_direction";
  type Forecast = { latitude?: number; longitude?: number; hourly?: Hourly<(number | null)[]> & { time: string[] } };
  const request = async (url: string): Promise<Forecast | null> => {
    try {
      const response = await fetch(url, { signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(15000)]) : AbortSignal.timeout(15000) });
      if (!response.ok) return null;
      const data = await response.json();
      if (!Array.isArray(data?.hourly?.time)) return null;
      // UTC was explicitly requested; local browser timezone must not shift the model slot.
      data.hourly.time = data.hourly.time.map((time: string) => /(?:Z|[+-]\d{2}:\d{2})$/.test(time) ? time : `${time}Z`);
      return data;
    } catch (error) {
      if (signal?.aborted) throw error;
      return null;
    }
  };
  const [marine, weather] = await Promise.all([
    request(`${MARINE_URL}?${common}&cell_selection=sea&hourly=${marineFields}`),
    request(`${WEATHER_URL}?${common}&wind_speed_unit=kmh&hourly=temperature_2m,wind_speed_10m,wind_direction_10m,visibility,weather_code`),
  ]);
  const times = [...new Set([...(marine?.hourly?.time ?? []), ...(weather?.hourly?.time ?? [])])].filter(t => Number.isFinite(Date.parse(t))).sort();
  const idx = nearestHourIndex(times);
  const nowIso = times[idx] ?? "";
  const nearNow = Math.abs(Date.parse(nowIso) - Date.now()) <= 3600000;
  const at = (provider: Forecast | null, key: string, iso: string): number | null => {
    const i = provider?.hourly?.time.indexOf(iso) ?? -1;
    return i >= 0 ? asNumber(provider?.hourly?.[key]?.[i]) : null;
  };
  const m = (key: string) => {
    const v = nearNow ? at(marine, key, nowIso) : null;
    return v == null || key !== "sea_surface_temperature" && v < 0 || key.endsWith("direction") && v > 360 ? null : v;
  };
  const w = (key: string) => nearNow ? at(weather, key, nowIso) : null;
  const sources = [marine ? "Open-Meteo Marine" : null, weather ? "Open-Meteo Weather" : null].filter((x): x is string => x != null);
  const retrievedAt = new Date().toISOString();
  const current: MarineSnapshot = {
    time: nowIso, waveHeightM: m("wave_height"), wavePeriodS: m("wave_period"),
    seaTemperatureC: m("sea_surface_temperature"), waveDirectionDeg: m("wave_direction"),
    windWaveHeightM: m("wind_wave_height"), windWaveDirectionDeg: m("wind_wave_direction"), windWavePeriodS: m("wind_wave_period"),
    swellWaveHeightM: m("swell_wave_height"), swellWaveDirectionDeg: m("swell_wave_direction"), swellWavePeriodS: m("swell_wave_period"),
    oceanCurrentSpeedKmh: m("ocean_current_velocity"), oceanCurrentDirectionDeg: m("ocean_current_direction"),
    windSpeedKmh: w("wind_speed_10m"), windDirectionDeg: w("wind_direction_10m"),
    visibilityKm: w("visibility") == null ? null : w("visibility")! / 1000,
    airTemperatureC: w("temperature_2m"), weatherCode: w("weather_code"),
    fetchedAt: Date.now(), dataMode: nearNow && sources.length > 0 ? "fresh" : "unavailable", sources,
    issuedAt: null, forecastValidAt: nearNow ? nowIso : null, retrievedAt,
    marineForecastValidAt: nearNow && marine?.hourly?.time.includes(nowIso) ? nowIso : null,
    weatherForecastValidAt: nearNow && weather?.hourly?.time.includes(nowIso) ? nowIso : null,
    measurementKind: "model_forecast",
    sampledMarineCoords: typeof marine?.latitude === "number" && typeof marine?.longitude === "number" ? { lat: marine.latitude, lon: marine.longitude } : null,
  };
  if ([current.waveHeightM, current.seaTemperatureC, current.oceanCurrentSpeedKmh, current.windSpeedKmh, current.airTemperatureC].every(v => v == null)) current.dataMode = "unavailable";
  const point = (iso: string): ForecastPoint => {
    const wave = at(marine, "wave_height", iso), wind = at(weather, "wind_speed_10m", iso);
    return { time: iso, waveHeightM: wave, windSpeedKmh: wind, level: safetyFrom(wave, wind) };
  };
  return { current, forecast: nearNow ? times.slice(idx, idx + 13).map(point) : [], past: times.slice(Math.max(0, idx - 24), idx).map(point), tide: null, alerts: [], connectivityMode: "direct" };
}

export async function fetchMarineBundle(c: Coords, signal?: AbortSignal): Promise<MarineBundle> {
  try {
    const bundle = await fetchBackendMarineBundle(c, signal);
    if (bundle.current.dataMode !== "unavailable") return bundle;
    const fallback = await fetchOpenMeteoMarineBundle(c, signal);
    return { ...fallback, tide: bundle.tide, alerts: bundle.alerts };
  } catch (error) {
    if ((error as Error)?.name === "AbortError") throw error;
    return fetchOpenMeteoMarineBundle(c, signal);
  }
}

export const WEATHER_CODES_LOCALIZED: Record<string, Record<number, string>> = {
  en: {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Freezing fog", 51: "Light drizzle", 53: "Drizzle",
    55: "Heavy drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain",
    71: "Light snow", 80: "Rain showers", 81: "Heavy showers",
    82: "Violent showers", 95: "Thunderstorm", 96: "Thunderstorm with hail",
    99: "Severe thunderstorm",
  },
  hi: {
    0: "साफ आसमान", 1: "मुख्य रूप से साफ", 2: "आंशिक रूप से बादल", 3: "घने बादल",
    45: "कोहरा", 48: "घना कोहरा", 51: "हल्की बूंदाबांदी", 53: "बूंदाबांदी",
    55: "भारी बूंदाबांदी", 61: "हल्की बारिश", 63: "बारिश", 65: "भारी बारिश",
    71: "हल्की बर्फबारी", 80: "बारिश की बौछारें", 81: "तेज़ बौछारें",
    82: "मूसलाधार बारिश", 95: "गरज के साथ तूफान", 96: "ओलावृष्टि के साथ तूफान",
    99: "भीषण तूफान",
  },
  gu: {
    0: "ચોખ્ખું આકાશ", 1: "મુખ્યત્વે સ્વચ્છ", 2: "અંશતઃ વાદળછાયું", 3: "વાદળછાયું",
    45: "ધૂમ્મસ", 48: "ગાઢ ધૂમ્મસ", 51: "હળવી ઝરમર", 53: "ઝરમર વરસાદ",
    55: "ભારે ઝરમર", 61: "હળવો વરસાદ", 63: "વરસાદ", 65: "ભારે વરસાદ",
    71: "બરફવર્ષા", 80: "વરસાદી ઝાપટાં", 81: "ભારે ઝાપટાં",
    82: "મુશળધાર વરસાદ", 95: "ગાજવીજ સાથે વાવાઝોડું", 96: "કરા સાથે વાવાઝોડું",
    99: "તીવ્ર વાવાઝોડું",
  },
  mr: {
    0: "निरभ्र आकाश", 1: "मुख्यतः स्वच्छ", 2: "काही प्रमाणात ढगाळ", 3: "ढगाळ",
    45: "धुके", 48: "दाट धुके", 51: "हलकी रिमझिम", 53: "रिमझिम",
    55: "जोरदार रिमझिम", 61: "हलका पाऊस", 63: "पाऊस", 65: "मुसळधार पाऊस",
    71: "हिमवृष्टी", 80: "पावसाच्या सरी", 81: "जोरदार सरी",
    82: "अतिवृष्टी", 95: "वादळी पाऊस", 96: "गारांसह वादळ",
    99: "तीव्र वादळ",
  },
  ta: {
    0: "தெளிவான வானம்", 1: "பெரும்பாலும் தெளிவு", 2: "பகுதி மேகமூட்டம்", 3: "முழு மேகமூட்டம்",
    45: "பனிமூட்டம்", 48: "அடர்ந்த பனி", 51: "லேசான தூறல்", 53: "தூறல்",
    55: "கனத்த தூறல்", 61: "லேசான மழை", 63: "மழை", 65: "கனமழை",
    71: "பனிப்பொழிவு", 80: "மழைச் சாரல்", 81: "கனத்த சாரல்",
    82: "பெரு மழை", 95: "இடிமின்னலுடன் புயல்", 96: "ஆலங்கட்டி மழை புயல்",
    99: "கடும் புயல்",
  },
  te: {
    0: "నిర్మలమైన ఆకాశం", 1: "ఎక్కువగా స్పష్టం", 2: "పాక్షికంగా మేఘావృతం", 3: "పూర్తిగా మేఘావృతం",
    45: "మంచు", 48: "దట్టమైన మంచు", 51: "తేలికపాటి చినుకులు", 53: "చిరుజల్లులు",
    55: "భారీ చినుకులు", 61: "తేలికపాటి వర్షం", 63: "వర్షం", 65: "భారీ వర్షం",
    71: "మంచు కురవడం", 80: "వర్షపు జల్లులు", 81: "భారీ జల్లులు",
    82: "కుండపోత వర్షం", 95: "ఉరుములతో కూడిన తుఫాను", 96: "వడగండ్ల వాన తుఫాను",
    99: "తీవ్రమైన తుఫాను",
  },
  ml: {
    0: "തെളിഞ്ഞ ആകാശം", 1: "പൊതുവെ തെളിഞ്ഞത്", 2: "ഭാഗികമായി മേഘാവൃതം", 3: "മേഘാവൃതം",
    45: "മൂടൽമഞ്ഞ്", 48: "കനത്ത മൂടൽമഞ്ഞ്", 51: "നേരിയ ചാറ്റൽമഴ", 53: "ചാറ്റൽമഴ",
    55: "കനത്ത ചാറ്റൽ", 61: "നേരിയ മഴ", 63: "മഴ", 65: "കനത്ത മഴ",
    71: "മഞ്ഞുവീഴ്ച", 80: "മഴക്കാറ്റ്", 81: "കനത്ത മഴത്തുള്ളികൾ",
    82: "തീവ്രമഴ", 95: "ഇടിമിന്നലോടുകൂടിയ കാറ്റ്", 96: "ആലിപ്പഴത്തോട് കൂടിയ കാറ്റ്",
    99: "അതിതീവ്ര കൊടുങ്കാറ്റ്",
  },
  bn: {
    0: "পরিষ্কার আকাশ", 1: "প্রধানত পরিষ্কার", 2: "আংশিক মেঘলা", 3: "মেঘলা",
    45: "কুয়াশা", 48: "ঘন কুয়াশা", 51: "হালকা গুঁড়ি গুঁড়ি বৃষ্টি", 53: "গুঁড়ি গুঁড়ি বৃষ্টি",
    55: "ভারী গুঁড়ি গুঁড়ি বৃষ্টি", 61: "হালকা বৃষ্টি", 63: "বৃষ্টি", 65: "ভারী বৃষ্টিপাত",
    71: "তুষারপাত", 80: "বৃষ্টির ঝলকানি", 81: "ভারী বৃষ্টির ঝাপটা",
    82: "প্রবল বর্ষণ", 95: "বজ্রবিদ্যুৎ সহ ঝড়", 96: "শিলাবৃষ্টি সহ ঝড়",
    99: "মারাত্মক ঘূর্ণিঝড়",
  },
  kn: {
    0: "ಸ್ವಚ್ಛ ಆಕಾಶ", 1: "ಹೆಚ್ಚಾಗಿ ಸ್ವಚ್ಛ", 2: "ಭಾಗಶಃ ಮೋಡ", 3: "ಮೋಡ ಕವಿದ",
    45: "ಮಂಜು", 48: "ದಟ್ಟ ಮಂಜು", 51: "ಹಗುರ ತುಂತುರು", 53: "ತುಂತುರು ಮಳೆ",
    55: "ಭಾರೀ ತುಂತುರು", 61: "ಹಗುರ ಮಳೆ", 63: "ಮಳೆ", 65: "ಭಾರೀ ಮಳೆ",
    71: "ಹಿಮಪಾತ", 80: "ಮಳೆಯ ಸಿಂಚನ", 81: "ಭಾರೀ ಸಿಂಚನ",
    82: "ಬಿರುಗಾಳಿ ಮಳೆ", 95: "ಗುಡುಗು ಸಹಿತ ಬಿರುಗಾಳಿ", 96: "ಆಲಿಕಲ್ಲು ಸಹಿತ ಬಿರುಗಾಳಿ",
    99: "ತೀವ್ರ ಬಿರುಗಾಳಿ",
  },
  or: {
    0: "ପରିଷ୍କାର ଆକାଶ", 1: "ପ୍ରାୟତଃ ପରିଷ୍କାର", 2: "ଆଂଶିକ ମେଘୁଆ", 3: "ମେଘୁଆ",
    45: "କୁହୁଡ଼ି", 48: "ଘନ କୁହୁଡ଼ି", 51: "ହାଲୁକା ଝିପିଝିପି ବର୍ଷା", 53: "ଝିପିଝିପି ବର୍ଷା",
    55: "ପ୍ରବଳ ଝିପିଝିପି ବର୍ଷା", 61: "ହାଲୁକା ବର୍ଷା", 63: "ବର୍ଷା", 65: "ପ୍ରବଳ ବର୍ଷା",
    71: "ତୁଷାରପାତ", 80: "ବର୍ଷା ଝଲକ", 81: "ପ୍ରବଳ ବର୍ଷା ଝଲକ",
    82: "ମୂଷଳଧାରା ବର୍ଷା", 95: "ଘଡ଼ଘଡ଼ି ସହ ଝଡ଼", 96: "କୁଆପଥର ସହ ଝଡ଼",
    99: "ଭୟଙ୍କର ଝଡ଼",
  },
  pa: {
    0: "ਸਾਫ਼ ਅਸਮਾਨ", 1: "ਜ਼ਿਆਦਾਤਰ ਸਾਫ਼", 2: "ਅੰਸ਼ਕ ਤੌਰ 'ਤੇ ਬੱਦਲਵਾਈ", 3: "ਘਣੇ ਬੱਦਲ",
    45: "ਧੁੰਦ", 48: "ਸੰਘਣੀ ਧੁੰਦ", 51: "ਹਲਕੀ ਬੂੰਦਾ-ਬਾਂਦੀ", 53: "ਬੂੰਦਾ-ਬਾਂਦੀ",
    55: "ਤੇਜ਼ ਬੂੰਦਾ-ਬਾਂਦੀ", 61: "ਹਲਕੀ ਬਾਰਿਸ਼", 63: "ਬਾਰਿਸ਼", 65: "ਭਾਰੀ ਬਾਰਿਸ਼",
    71: "ਬਰਫ਼ਬਾਰੀ", 80: "ਮੀਂਹ ਦੀਆਂ ਫੁਹਾਰਾਂ", 81: "ਤੇਜ਼ ਫੁਹਾਰਾਂ",
    82: "ਮੁਹਲੇਧਾਰ ਮੀਂਹ", 95: "ਗਰਜ ਨਾਲ ਤੂਫ਼ਾਨ", 96: "ਗੜਿਆਂ ਨਾਲ ਤੂਫ਼ਾਨ",
    99: "ਭਿਆਨਕ ਤੂਫ਼ਾਨ",
  },
};

export const WEATHER_CODES: Record<number, string> = WEATHER_CODES_LOCALIZED.en;

export function describeWeather(code: number | null, lang: string = "en"): string {
  if (code == null) return "\u2014";
  const dict = WEATHER_CODES_LOCALIZED[lang] || WEATHER_CODES_LOCALIZED.en;
  return dict[code] ?? WEATHER_CODES_LOCALIZED.en[code] ?? "\u2014";
}

export const COMPASS_DIRS_LOCALIZED: Record<string, string[]> = {
  en: ["N", "NE", "E", "SE", "S", "SW", "W", "NW"],
  hi: ["उत्तर", "उत्तर-पूर्व", "पूर्व", "दक्षिण-पूर्व", "दक्षिण", "दक्षिण-पश्चिम", "पश्चिम", "उत्तर-पश्चिम"],
  gu: ["ઉત્તર", "ઉત્તર-પૂર્વ", "પૂર્વ", "દક્ષિણ-પૂર્વ", "દક્ષિણ", "દક્ષિણ-પશ્ચિમ", "પશ્ચિમ", "ઉત્તર-પશ્ચિમ"],
  mr: ["उत्तर", "ईशान्य", "पूर्व", "आग्नेय", "दक्षिण", "नैऋत्य", "पश्चिम", "वायव्य"],
  ta: ["வடக்கு", "வடகிழக்கு", "கிழக்கு", "தென்கிழக்கு", "தெற்கு", "தென்மேற்கு", "மேற்கு", "வடமேற்கு"],
  te: ["ఉత్తరం", "ఈశాన్యం", "తూర్పు", "ఆగ్నేయం", "దక్షిణం", "నైరుతి", "పడమర", "వాయువ్యం"],
  ml: ["വടക്ക്", "വടക്കുകിഴക്ക്", "കിഴക്ക്", "തെക്കുകിഴക്ക്", "തെക്ക്", "തെക്കുപടിഞ്ഞാറ്", "പടിഞ്ഞാറ്", "വടക്കുപടിഞ്ഞാറ്"],
  bn: ["উত্তর", "উত্তর-পূর্ব", "পূর্ব", "দক্ষিণ-পূর্ব", "দক্ষিণ", "দক্ষিণ-পশ্চিম", "পশ্চিম", "উত্তর-পশ্চিম"],
  kn: ["ಉತ್ತರ", "ಈಶಾನ್ಯ", "ಪೂರ್ವ", "ಆಗ್ನೇಯ", "ದಕ್ಷಿಣ", "ನೈಋತ್ಯ", "ಪಶ್ಚಿಮ", "ವಾಯುವ್ಯ"],
  or: ["ଉତ୍ତର", "ଉତ୍ତର-ପୂର୍ବ", "ପୂର୍ବ", "ଦକ୍ଷିଣ-ପୂର୍ବ", "ଦକ୍ଷିଣ", "ଦକ୍ଷିଣ-ପଶ୍ଚିମ", "ପଶ୍ଚିମ", "ଉତ୍ତର-ପଶ୍ଚିମ"],
  pa: ["ਉੱਤਰ", "ਉੱਤਰ-ਪੂਰਬ", "ਪੂਰਬ", "ਦੱਖਣ-ਪੂਰਬ", "ਦੱਖਣ", "ਦੱਖਣ-ਪੱਛਮ", "ਪੱਛਮ", "ਉੱਤਰ-ਪੱਛਮ"],
};

export function compassDirection(deg: number | null, lang: string = "en"): string {
  if (deg == null || !Number.isFinite(deg)) return "\u2014";
  const dirs = COMPASS_DIRS_LOCALIZED[lang] || COMPASS_DIRS_LOCALIZED.en;
  const normalized = ((deg % 360) + 360) % 360;
  return dirs[Math.round(normalized / 45) % 8] ?? "\u2014";
}
