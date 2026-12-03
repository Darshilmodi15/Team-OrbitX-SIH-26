/**
 * Matsya (powered by ORCA) - Backend API Service Layer
 * Interfaces directly with FastAPI endpoints:
 * - /query & /api/chat
 * - /api/auth/* & /api/user/*
 * - /api/location/*
 * - /api/marine/* (conditions, risk, forecast)
 * - /api/marine-boundaries/* (eez, check)
 * - /api/geofences
 * - /api/voice/* (Bhashini AI STT & TTS)
 */

import { recordNetworkSample } from '@/lib/orca/connectivity';
const PRODUCTION_API_BASE_URL = 'https://api.matsya.app';
const PLACEHOLDER_BACKEND_HOSTS = new Set([
  'your-matsya-backend.onrender.com',
  'your-orca-backend.onrender.com',
]);

function isPlaceholderBackendUrl(rawUrl: string): boolean {
  if (!rawUrl || rawUrl.startsWith('/')) return false;
  try {
    const candidate = /^https?:\/\//i.test(rawUrl) ? rawUrl : `https://${rawUrl}`;
    const host = new URL(candidate).hostname.toLowerCase();
    return PLACEHOLDER_BACKEND_HOSTS.has(host);
  } catch {
    return false;
  }
}

function getApiBaseUrl(): string {
  const configuredUrl = (import.meta.env.VITE_API_BASE_URL || '').trim();
  const isPlaceholder = isPlaceholderBackendUrl(configuredUrl);
  let url = configuredUrl;

  if (!url || isPlaceholder) {
    url = import.meta.env.PROD ? PRODUCTION_API_BASE_URL : 'http://localhost:8000';
  }
  if (url.startsWith('/')) {
    return url.replace(/\/+$/, '') || '/';
  }
  if (!/^https?:\/\//i.test(url)) {
    url = `https://${url}`;
  }
  // Auto-resolve bare Render service slugs that lack .onrender.com (HTTPS hostname only)
  try {
    const parsed = new URL(url);
    if (
      parsed.protocol === 'https:' &&
      parsed.hostname &&
      !parsed.hostname.includes('.') &&
      !parsed.port &&
      parsed.hostname !== 'localhost'
    ) {
      parsed.hostname = `${parsed.hostname}.onrender.com`;
      url = parsed.origin;
    }
  } catch {
    // Keep original if unparseable
  }
  return url.replace(/\/+$/, '');
}

function istTodayIso(): string {
  try {
    return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date());
  } catch {
    return new Date().toISOString().split('T')[0];
  }
}

function formatApiDetail(detail: unknown, fallback: string): string {
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (
    detail &&
    typeof detail === 'object' &&
    'message' in detail &&
    typeof (detail as { message?: unknown }).message === 'string'
  ) {
    const msg = (detail as { message: string }).message.trim();
    if (msg) return msg;
  }
  if (Array.isArray(detail)) {
    const msgs = detail
      .map((item: any) => (typeof item === 'string' ? item : item?.msg))
      .filter((msg: any): msg is string => typeof msg === 'string' && msg.trim().length > 0);
    if (msgs.length > 0) return msgs.join('; ');
  }
  return fallback;
}

export const API_BASE_URL = getApiBaseUrl();

export interface BackendHealthStatus {
  ok: boolean;
  loginAvailable: boolean;
  status: string;
  checkedAt: number;
}

let lastWarmupAt = 0;
let lastBackendHealth: BackendHealthStatus | null = null;
const healthListeners = new Set<(status: BackendHealthStatus) => void>();
const WARMUP_THROTTLE_MS = 60_000;

function publishBackendHealth(next: BackendHealthStatus): BackendHealthStatus {
  lastBackendHealth = next;
  for (const listener of healthListeners) {
    try {
      listener(next);
    } catch {
      // ignore listener errors
    }
  }
  return next;
}

export function getLastBackendHealth(): BackendHealthStatus | null {
  return lastBackendHealth;
}

export function resetBackendHealthCache(): void {
  lastWarmupAt = 0;
  lastBackendHealth = null;
}

export function subscribeBackendHealth(
  listener: (status: BackendHealthStatus) => void,
): () => void {
  healthListeners.add(listener);
  return () => {
    healthListeners.delete(listener);
  };
}

export function reportBackendHealthUnavailable(): void {
  lastWarmupAt = 0;
  publishBackendHealth({
    ok: false,
    loginAvailable: false,
    status: 'unavailable',
    checkedAt: Date.now(),
  });
}

/** Active health check against GET /health (I2). Never throws; returns structured availability status. */
export async function checkBackendHealth(timeoutMs = 12_000): Promise<BackendHealthStatus> {
  if (typeof navigator !== 'undefined' && navigator.onLine === false) {
    return publishBackendHealth({
      ok: false,
      loginAvailable: false,
      status: 'offline',
      checkedAt: Date.now(),
    });
  }
  try {
    const response = await fetch(`${API_BASE_URL}/health`, {
      method: 'GET',
      mode: 'cors',
      cache: 'no-store',
      signal:
        typeof AbortSignal !== 'undefined' && 'timeout' in AbortSignal
          ? AbortSignal.timeout(timeoutMs)
          : undefined,
    });
    const data = await response.json().catch(() => null);
    const bodyStatus = typeof data?.status === 'string' ? data.status : response.ok ? 'healthy' : 'unhealthy';
    const loginAvailable =
      response.ok &&
      bodyStatus !== 'unhealthy' &&
      data?.login_available !== false;
    return publishBackendHealth({
      ok: response.ok && bodyStatus === 'healthy',
      loginAvailable,
      status: bodyStatus,
      checkedAt: Date.now(),
    });
  } catch {
    lastWarmupAt = 0;
    return publishBackendHealth({
      ok: false,
      loginAvailable: false,
      status: 'unavailable',
      checkedAt: Date.now(),
    });
  }
}

/** Fire-and-forget health ping to wake sleeping Render instances and update live status before login/register. */
export function warmUpBackend(force = false): void {
  if (typeof navigator !== "undefined" && navigator.onLine === false) return;
  const now = Date.now();
  if (!force && now - lastWarmupAt < WARMUP_THROTTLE_MS) return;
  lastWarmupAt = now;
  void checkBackendHealth(35_000);
}
let authFailureHandler: ((failedToken?: string) => void) | null = null;
export function setAuthFailureHandler(handler: ((failedToken?: string) => void) | null) { authFailureHandler = handler; }

function authToken(): string | null {
  try {
    const s = sessionStorage.getItem('orca.auth.session');
    if (s) return s;
    const l = localStorage.getItem('orca.auth.session');
    if (l) {
      sessionStorage.setItem('orca.auth.session', l);
      return l;
    }
  } catch {
    /* storage unavailable */
  }
  return null;
}

const verificationFlights = new Map<string, Promise<boolean>>();
async function verifyTokenStillValid(token: string): Promise<boolean> {
  if (!verificationFlights.has(token)) {
    const flight = (async () => {
      try {
        const res = await fetch(`${API_BASE_URL}/api/user/profile`, {
          headers: { Authorization: `Bearer ${token}` },
          signal: AbortSignal.timeout(8000),
        });
        return res.status !== 401;
      } catch {
        // Network timeout / glitch should never wipe user session
        return true;
      } finally {
        verificationFlights.delete(token);
      }
    })();
    verificationFlights.set(token, flight);
  }
  return verificationFlights.get(token)!;
}

export async function apiFetch(path: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers);
  const token = authToken();
  if (token) headers.set("Authorization", "Bearer " + token);
  const started = performance.now();
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...init, signal: init.signal ?? AbortSignal.timeout(60000), headers });
    // Expensive optional provider computations are not network-speed probes.
    if (!path.startsWith("/api/intelligence/")) recordNetworkSample(performance.now() - started, response.status >= 500 || response.status === 429);
  } catch (error) {
    if (!init.signal?.aborted) recordNetworkSample(performance.now() - started, true);
    throw error;
  }
  if (response.status === 401 && token && token === authToken()) {
    // Only invoke auth failure if the token is truly invalid on verified profile check
    verifyTokenStillValid(token).then((stillValid) => {
      if (!stillValid && token === authToken()) {
        authFailureHandler?.(token);
      }
    });
  }
  return response;
}

export interface QueryPayload {
  location: { lat: number; lon: number };
  date: string;
  question: string;
  language?: string;
  session_id?: string;
}

export interface ChatMessagePayload {
  snapshot_id?: string;
  requested_time?: string;
  message: string;
  location?: { lat: number; lon: number };
  location_name?: string;
  date?: string;
  language?: string;
  session_id?: string;
  history?: Array<{ role: string; text: string }>;
  request_id?: string;
}

export async function sendChatMessage(payload: ChatMessagePayload) {
  const endpoint = `${API_BASE_URL}/api/chat`;
  const startTime = performance.now();
  let response: Response | undefined;
  
  try {
    const requestBody = {
      message: payload.message,
      location: payload.location,
      ...(payload.location_name ? { location_name: payload.location_name } : {}),
      snapshot_id: payload.snapshot_id,
      requested_time: payload.requested_time,
      date: payload.date || istTodayIso(),
      language: payload.language || 'auto',
      session_id: payload.session_id,
      history: payload.history,
      request_id: payload.request_id,
    };

    // Render and upstream providers occasionally return a transient gateway
    // error on the first request. Keep the same request_id across one bounded
    // retry so the backend can deduplicate an already-accepted request.
    for (let attempt = 0; attempt < 2; attempt += 1) {
      try {
        response = await apiFetch(`/api/chat`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(requestBody),
          signal: AbortSignal.timeout(30000),
        });
      } catch (error) {
        if (attempt === 0 && error instanceof Error && !/AbortError|TimeoutError|time(?:d\s*)?out/i.test(error.name + ' ' + error.message)) {
          await new Promise((resolve) => setTimeout(resolve, 150));
          continue;
        }
        throw error;
      }
      if (attempt === 0 && [502, 503, 504, 429].includes(response.status)) {
        await new Promise((resolve) => setTimeout(resolve, 150));
        continue;
      }
      break;
    }
    if (!response) throw new Error('No chat response');

    const elapsedMs = Math.round(performance.now() - startTime);

    if (!response.ok) {
      let errorDetail = `HTTP ${response.status} ${response.statusText}`;
      try {
        const errorData = await response.json();
        if (errorData.detail) {
          errorDetail = typeof errorData.detail === 'string' ? errorData.detail : JSON.stringify(errorData.detail);
        }
      } catch {
        // Non-JSON response (e.g. 502/504 gateway or proxy HTML)
        try {
          const rawText = await response.text();
          if (rawText) errorDetail += ` - ${rawText.slice(0, 150)}`;
        } catch {
          // ignore
        }
      }

      console.error(`[Matsya API Error] POST ${endpoint} failed (${response.status}) in ${elapsedMs}ms:`, errorDetail);
      if ([502, 503, 504].includes(response.status) && errorDetail === 'AI_PROVIDER_UNAVAILABLE') {
        throw Object.assign(new Error('Matsya’s AI provider is temporarily unavailable. Please try again later.'), { code: 'AI_PROVIDER_UNAVAILABLE' });
      }
      throw new Error(`API route failed: ${errorDetail} (Endpoint: ${endpoint})`);
    }

    const data = await response.json();
    console.debug(`[Matsya API Success] POST ${endpoint} completed in ${elapsedMs}ms.`);
    return data;
  } catch (error: any) {
    const elapsedMs = Math.round(performance.now() - startTime);
    if (error.name === 'TypeError' && error.message?.includes('fetch')) {
      console.error(`[Matsya Network Failure] Unable to reach backend at ${endpoint} (${elapsedMs}ms). Possible causes: backend offline, CORS blocked, or mixed-content (HTTPS/HTTP).`);
      throw new Error(`Unable to reach Matsya backend at ${API_BASE_URL}. Ensure the backend is active and CORS is allowed.`);
    } else if (error.name === 'AbortError' || error.name === 'TimeoutError' || /time(?:d\s*)?out/i.test(error.message || '')) {
      console.error(`[Matsya Timeout] Request to ${endpoint} timed out after ${elapsedMs}ms.`);
      throw new Error(`Request to Matsya conversation API timed out after ${elapsedMs}ms.`);
    }
    console.error(`[Matsya API Exception] Request to ${endpoint} failed:`, error);
    throw error;
  }
}

export async function fetchConversations() {
  const response = await apiFetch('/api/conversations');
  if (!response.ok) throw new Error(`Failed to load conversations (${response.status})`);
  return response.json();
}

export async function createConversation(title = 'New conversation') {
  const response = await apiFetch('/api/conversations', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title }) });
  if (!response.ok) throw new Error(`Failed to create conversation (${response.status})`);
  return response.json();
}

export async function deleteConversation(id: string) {
  const response = await apiFetch(`/api/conversations/${encodeURIComponent(id)}`, { method: 'DELETE' });
  if (!response.ok) throw new Error(`Failed to delete conversation (${response.status})`);
}

export async function fetchActiveSos() {
  const response = await apiFetch('/api/emergency/sos/active');
  if (!response.ok) throw new Error(`Failed to load SOS requests (${response.status})`);
  return response.json();
}

export async function queryORCA(payload: QueryPayload) {
  try {
    const response = await fetch(`${API_BASE_URL}/query`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    });

    if (!response.ok) {
      let errorMsg = `Server error (${response.status})`;
      try {
        const errorData = await response.json();
        if (errorData.detail) {
          errorMsg = typeof errorData.detail === 'string' ? errorData.detail : JSON.stringify(errorData.detail);
        }
      } catch {
        // Fallback to generic message
      }
      throw new Error(errorMsg);
    }

    return await response.json();
  } catch (error: any) {
    if (error.name === 'TypeError' && error.message?.includes('fetch')) {
      throw new Error('Unable to reach Matsya backend. Please ensure the backend server is running at ' + API_BASE_URL);
    }
    throw error;
  }
}

/* ==========================================================================
   Authentication & User Management APIs
   ========================================================================== */

export async function registerUser(payload: {
  name: string;
  email?: string;
  mobile_number?: string;
  password?: string;
  preferred_language?: string;
  role?: string;
}) {
  const response = await fetch(`${API_BASE_URL}/api/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal: AbortSignal.timeout(60000),
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw Object.assign(
      new Error(formatApiDetail(err.detail, 'Registration failed')),
      { status: response.status, code: typeof err.detail === 'object' ? err.detail?.code : err.detail },
    );
  }
  return await response.json();
}

export async function verifyEmailOtp(email: string, code: string) {
  const response = await fetch(`${API_BASE_URL}/api/auth/verify-email`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal: AbortSignal.timeout(30000),
    body: JSON.stringify({ email, code }),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw Object.assign(
      new Error(formatApiDetail(err.detail, 'Verification failed')),
      { status: response.status, code: typeof err.detail === 'object' ? err.detail?.code : undefined },
    );
  }
  return await response.json();
}

export async function resendVerificationOtp(email: string) {
  const response = await fetch(`${API_BASE_URL}/api/auth/resend-verification`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal: AbortSignal.timeout(30000),
    body: JSON.stringify({ email }),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    const retryAfter =
      typeof err.detail === 'object' && typeof err.detail?.retry_after_seconds === 'number'
        ? err.detail.retry_after_seconds
        : Number(response.headers.get('Retry-After')) || undefined;
    throw Object.assign(
      new Error(formatApiDetail(err.detail, 'Could not resend verification code')),
      {
        status: response.status,
        code: typeof err.detail === 'object' ? err.detail?.code : undefined,
        retryAfterSeconds: retryAfter,
      },
    );
  }
  return await response.json();
}

export async function loginUser(email_or_phone: string, password: string) {
  const response = await fetch(`${API_BASE_URL}/api/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal: AbortSignal.timeout(60000),
    body: JSON.stringify({ email_or_phone, password }),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    if (
      response.status === 403 &&
      err.detail &&
      typeof err.detail === 'object' &&
      err.detail.code === 'EMAIL_VERIFICATION_REQUIRED'
    ) {
      throw Object.assign(
        new Error(formatApiDetail(err.detail, 'Please verify your email address before signing in.')),
        {
          status: 403,
          code: 'EMAIL_VERIFICATION_REQUIRED',
          email: err.detail.email,
          resendCooldownSeconds: err.detail.resend_cooldown_seconds ?? 60,
        },
      );
    }
    throw new Error(formatApiDetail(err.detail, 'Login failed'));
  }
  return await response.json();
}

export async function loginGoogle(googleToken: string, preferredLanguage = 'en') {
  const response = await fetch(`${API_BASE_URL}/api/auth/google`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal: AbortSignal.timeout(60000),
    body: JSON.stringify({ google_token: googleToken, preferred_language: preferredLanguage }),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new Error(typeof err.detail === 'string' ? err.detail : 'Google sign-in failed. Please retry.');
  }
  return response.json();
}

export async function getUserProfile(token?: string) {
  const headers: Record<string, string> = {};
  if (token) headers['Authorization'] = 'Bearer ' + token;
  const response = await fetch(`${API_BASE_URL}/api/user/profile`, { headers, signal: AbortSignal.timeout(15000) });
  if (!response.ok) {
    throw Object.assign(new Error('Failed to retrieve user profile'), { status: response.status });
  }
  return await response.json();
}

export async function updateUserProfile(payload: any, token: string) {
  const response = await fetch(`${API_BASE_URL}/api/user/profile`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
      Authorization: 'Bearer ' + token,
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error('Failed to update profile');
  }
  return await response.json();
}

/* ==========================================================================
   Location & Coastal Validation APIs
   ========================================================================== */

export async function validateLocation(lat: number, lon: number, accuracy_m?: number) {
  const response = await fetch(`${API_BASE_URL}/api/location/validate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ lat, lon, accuracy_m }),
  });
  if (!response.ok) {
    throw new Error('Location validation failed');
  }
  return await response.json();
}

export async function updateUserLocation(lat: number, lon: number, accuracy_m?: number, token?: string) {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (token) headers['Authorization'] = 'Bearer ' + token;
  const response = await apiFetch('/api/location/update', {
    method: 'POST',
    headers,
    body: JSON.stringify({ lat, lon, accuracy_m }),
  });
  if (!response.ok) {
    throw new Error('Failed to update location');
  }
  return await response.json();
}

/* ==========================================================================
   Marine Weather, Risk & Forecast Telemetry APIs
   ========================================================================== */

export async function fetchMarineConditions(lat: number, lon: number, date?: string) {
  const qDate = date ? `&date=${date}` : '';
  const response = await fetch(`${API_BASE_URL}/api/marine/conditions?lat=${lat}&lon=${lon}${qDate}`);
  if (!response.ok) {
    throw new Error('Failed to fetch marine conditions');
  }

  return await response.json();
}

export async function fetchOceanAnalytics(lat: number, lon: number, region?: string) {
  const query = new URLSearchParams({ lat: String(lat), lon: String(lon) });
  if (region) query.set("region", region);
  const response = await fetch(API_BASE_URL + "/api/analytics/ocean?" + query.toString());
  if (!response.ok) throw new Error("Failed to fetch ocean analytics");
  return await response.json();
}

export async function fetchMarineRisk(lat: number, lon: number, date?: string) {
  const qDate = date ? `&date=${date}` : '';
  const response = await fetch(`${API_BASE_URL}/api/marine/risk?lat=${lat}&lon=${lon}${qDate}`);
  if (!response.ok) {
    throw new Error('Failed to fetch marine risk');
  }
  return await response.json();
}

export async function fetchMarineForecast(lat: number, lon: number, date?: string) {
  const qDate = date ? `&date=${date}` : '';
  const response = await fetch(`${API_BASE_URL}/api/marine/forecast?lat=${lat}&lon=${lon}${qDate}`);
  if (!response.ok) {
    throw new Error('Failed to fetch marine forecast');
  }
  return await response.json();
}

export async function fetchMarineTide(lat: number, lon: number) {
  try {
    const response = await fetch(`${API_BASE_URL}/api/marine/tide?lat=${lat}&lon=${lon}`);
    if (!response.ok) {
      return { status: 'unavailable', high_tide_time: null, low_tide_time: null, message: 'Tide feed unavailable' };
    }
    return await response.json();
  } catch {
    return { status: 'unavailable', high_tide_time: null, low_tide_time: null, message: 'Tide feed unavailable' };
  }
}

export async function fetchPFZDataset(sector?: string, lat?: number, lon?: number, language: string = 'en') {
  const params = new URLSearchParams();
  if (sector) params.set('sector', sector);
  if (lat != null && Number.isFinite(lat)) params.set('lat', String(lat));
  if (lon != null && Number.isFinite(lon)) params.set('lon', String(lon));
  if (language) params.set('language', language);
  const qs = params.toString() ? `?${params.toString()}` : '';
  const response = await fetch(`${API_BASE_URL}/api/pfz${qs}`, { signal: AbortSignal.timeout(15000) });
  if (!response.ok) {
    throw new Error('Failed to fetch Potential Fishing Zone dataset');
  }
  return await response.json();
}

export async function fetchPFZSectors() {
  const response = await fetch(`${API_BASE_URL}/api/pfz/sectors`, { signal: AbortSignal.timeout(10000) });
  if (!response.ok) {
    throw new Error('Failed to fetch coastal sectors');
  }
  return await response.json();
}

export async function fetchProviderHealth() {
  const response = await fetch(`${API_BASE_URL}/api/health/providers`, { signal: AbortSignal.timeout(10000) });
  if (!response.ok) {
    throw new Error('Failed to fetch provider health');
  }
  return await response.json();
}

export async function fetchSatelliteStatus() {
  const response = await fetch(`${API_BASE_URL}/api/satellite/status`, { signal: AbortSignal.timeout(10000) });
  if (!response.ok) {
    throw new Error('Failed to fetch satellite status');
  }
  return await response.json();
}


/* ==========================================================================
   Marine Boundaries & GIS APIs
   ========================================================================== */

export async function fetchMarineBoundariesEEZ(mrgid: number = 8480): Promise<any | null> {
  try {
    const response = await fetch(`${API_BASE_URL}/api/marine-boundaries/eez?mrgid=${mrgid}`);
    if (response.ok) {
      return await response.json();
    }
  } catch (err) {
    console.warn('Could not fetch Marine Boundaries EEZ:', err);
  }
  return null;
}

export async function fetchInternationalBoundaries(forceRefresh: boolean = false): Promise<any | null> {
  try {
    const response = await fetch(`${API_BASE_URL}/api/marine-boundaries/international?force_refresh=${forceRefresh}`);
    if (response.ok) {
      return await response.json();
    }
  } catch (err) {
    console.warn('Could not fetch International Boundaries:', err);
  }
  return null;
}

export async function checkMarineBoundary(lat: number, lon: number, mrgid: number = 8480): Promise<any | null> {
  try {
    const response = await fetch(`${API_BASE_URL}/api/marine-boundaries/check?lat=${lat}&lon=${lon}&mrgid=${mrgid}`);
    if (response.ok) {
      return await response.json();
    }
  } catch (err) {
    console.warn('Could not check marine boundary:', err);
  }
  return null;
}

export async function fetchGeofences(lat?: number, lon?: number): Promise<any | null> {
  try {
    const query = lat !== undefined && lon !== undefined ? `?lat=${lat}&lon=${lon}` : '';
    const response = await fetch(`${API_BASE_URL}/api/geofences${query}`);
    if (response.ok) {
      return await response.json();
    }
  } catch (err) {
    console.warn('Could not fetch geofences:', err);
  }
  return null;
}

/* ==========================================================================
   Bhashini Voice & Speech APIs
   ========================================================================== */

export async function transcribeVoiceAudio(
  audioBlob: Blob,
  language: string = 'auto',
  filename?: string
): Promise<{
  transcript: string;
  language: string;
  language_code?: string;
  language_name?: string;
  english_transcript: string;
  source: string;
  is_mock?: boolean;
}> {
  let ext = 'webm';
  if (audioBlob.type.includes('ogg')) ext = 'ogg';
  else if (audioBlob.type.includes('mp4')) ext = 'mp4';
  else if (audioBlob.type.includes('mpeg') || audioBlob.type.includes('mp3')) ext = 'mp3';
  else if (audioBlob.type.includes('wav')) ext = 'wav';
  else if (audioBlob.type.includes('webm')) ext = 'webm';
  else if (filename) {
    const lowerName = filename.toLowerCase();
    if (lowerName.endsWith('.wav')) ext = 'wav';
    else if (lowerName.endsWith('.mp3')) ext = 'mp3';
    else if (lowerName.endsWith('.mp4')) ext = 'mp4';
    else if (lowerName.endsWith('.ogg')) ext = 'ogg';
  }

  const fallbackMime: Record<string, string> = {
    wav: 'audio/wav',
    mp3: 'audio/mpeg',
    mp4: 'audio/mp4',
    ogg: 'audio/ogg',
    webm: 'audio/webm',
  };
  const uploadBlob = audioBlob.type ? audioBlob : new Blob([audioBlob], { type: fallbackMime[ext] || 'audio/webm' });
  const finalFilename = filename || `recording.${ext}`;
  const formData = new FormData();
  formData.append('file', uploadBlob, finalFilename);
  formData.append('language', language);

  const response = await apiFetch('/api/voice/transcribe', {
    method: 'POST',
    body: formData,
    signal: AbortSignal.timeout(30000),
  });

  if (!response.ok) {
    throw new Error(`Voice transcription failed with status ${response.status}`);
  }

  return await response.json();
}

export async function synthesizeVoiceAudio(
  text: string,
  language: string = 'en',
  speaker: string = 'kavya'
): Promise<{
  is_mock?: boolean;
  audio_base64: string | null;
  audio_format: string;
  speaker: string;
  source: string;
}> {
  const response = await apiFetch('/api/voice/speak', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    signal: AbortSignal.timeout(30000),
    body: JSON.stringify({
      text,
      language,
      speaker,
    }),
  });

  if (!response.ok) {
    throw new Error(`Voice synthesis failed with status ${response.status}`);
  }

  return await response.json();
}

/* ==========================================================================
   Safety Notifications & Alerts APIs
   ========================================================================== */

export interface InAppNotification {
  id: string;
  user_id?: string | null;
  title: string;
  message: string;
  severity: string;
  category: string;
  source: string;
  timestamp: string;
  is_read: boolean;
  language?: string | null;
  translated_title?: string | null;
  translated_message?: string | null;
  action_link?: string | null;
  metadata?: Record<string, unknown> | null;
}

export interface InAppNotificationsResponse {
  unread_count: number;
  notifications: InAppNotification[];
}

export async function fetchNotifications(
  userId?: string,
  token?: string,
): Promise<InAppNotificationsResponse> {
  const headers: Record<string, string> = {};
  if (token) headers['Authorization'] = 'Bearer ' + token;
  const query = userId ? `?user_id=${encodeURIComponent(userId)}` : '';
  const response = await apiFetch(`/api/notifications${query}`, { headers });
  if (!response.ok) {
    throw new Error('Failed to fetch notifications');
  }
  return await response.json();
}

export async function markNotificationAsRead(notificationId: string) {
  const response = await apiFetch(`/api/notifications/${encodeURIComponent(notificationId)}/read`, {
    method: 'PATCH',
  });
  if (!response.ok) {
    throw new Error('Failed to mark notification as read');
  }
  return await response.json();
}

export async function markAllNotificationsAsRead(userId?: string, token?: string) {
  const headers: Record<string, string> = {};
  if (token) headers['Authorization'] = 'Bearer ' + token;
  const query = userId ? `?user_id=${encodeURIComponent(userId)}` : '';
  const response = await apiFetch(`/api/notifications/read-all${query}`, {
    method: 'POST',
    headers,
  });
  if (!response.ok) {
    throw new Error('Failed to mark all notifications as read');
  }
  return await response.json();
}

export async function checkLocationSafetyAlerts(
  lat: number,
  lon: number,
  previousLat?: number,
  previousLon?: number,
  userId?: string
) {
  const response = await apiFetch('/api/notifications/check', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      lat,
      lon,
      previous_lat: previousLat,
      previous_lon: previousLon,
      user_id: userId || 'anonymous_session',
    }),
  });
  if (!response.ok) {
    throw new Error('Failed to check location safety alerts');
  }
  return await response.json();
}

/* ==========================================================================
   Emergency Services & SOS APIs
   ========================================================================== */

export async function fetchEmergencyContacts(region?: string) {
  const query = region ? `?region=${encodeURIComponent(region)}` : '';
  const response = await fetch(`${API_BASE_URL}/api/emergency/contacts${query}`);
  if (!response.ok) {
    throw new Error('Failed to fetch emergency contacts');
  }
  return await response.json();
}

export async function broadcastSOS(payload: {
  location_name?: string;
  location_source?: "selected" | "gps" | "manual" | "unspecified";
  vessel_name?: string;
  registration_no?: string;
  lat: number;
  lon: number;
  accuracy_m?: number | null;
  location_timestamp?: string | null;
  reporter_name?: string | null;
  crew_count?: number;
  emergency_nature: string;
  notes?: string;
  contact_phone?: string;
  is_simulation?: boolean;
}) {
  const response = await apiFetch('/api/emergency/sos', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new Error(error?.detail === 'SOS_SELECTED_LOCATION_CHANGED' ? 'SOS_SELECTED_LOCATION_CHANGED' : 'SOS_STORAGE_UNAVAILABLE');
  }
  const result = await response.json();
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new Event('matsya:notifications-refresh'));
  }
  return result;
}

export async function fetchActiveSOS() {
  const response = await apiFetch('/api/emergency/sos/active');
  if (!response.ok) {
    throw new Error('Failed to fetch active SOS broadcasts');
  }
  return await response.json();
}

/* ==========================================================================
   Government Announcements & Policy Documents APIs
   ========================================================================== */

export async function fetchGovernmentAnnouncements(
  state?: string,
  category?: string,
  urgentOnly?: boolean
) {
  const params = new URLSearchParams();
  if (state) params.append('state', state);
  if (category) params.append('category', category);
  if (urgentOnly) params.append('urgent_only', 'true');

  const query = params.toString() ? `?${params.toString()}` : '';
  const response = await fetch(`${API_BASE_URL}/api/government/announcements${query}`);
  if (!response.ok) {
    throw new Error('Failed to fetch government announcements');
  }
  return await response.json();
}

export async function fetchGovernmentAnnouncementDetails(id: string) {
  const response = await fetch(`${API_BASE_URL}/api/government/announcements/${id}`);
  if (!response.ok) {
    throw new Error('Failed to fetch announcement details');
  }
  return await response.json();
}

export async function publishGovernmentAnnouncement(payload: any) {
  const response = await apiFetch(`/api/government/announcements`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error('Failed to publish announcement');
  }
  return await response.json();
}

export async function fetchGovernmentDocuments() {
  const response = await fetch(`${API_BASE_URL}/api/government/documents`);
  if (!response.ok) {
    throw new Error('Failed to fetch government policy documents');
  }
  return await response.json();
}

/* ==========================================================================
   Historical Marine Comparison APIs
   (Admin & Officer portal APIs live in ./portal-api.ts to stay out of the public entry bundle.)
   ========================================================================== */

export async function fetchHistoricalComparison(lat: number, lon: number, periodHours: number = 24) {
  const response = await fetch(
    `${API_BASE_URL}/api/marine/historical-comparison?lat=${lat}&lon=${lon}&period_hours=${periodHours}`
  );
  if (!response.ok) {
    throw new Error('Failed to fetch historical marine comparison');
  }
  return await response.json();
}

export type UserProfile = any;
export type GovernmentAnnouncement = any;
export type GovernmentDocument = any;
export type SystemHealth = any;
export const createGovernmentAnnouncement = publishGovernmentAnnouncement;
export const updateLocation = updateUserLocation;

export async function runKillerDemo(language: string = 'en') {
  const response = await fetch(`${API_BASE_URL}/api/demo/dahanu?language=${language}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
  });
  if (!response.ok) {
    throw new Error(`Killer demo failed (${response.status})`);
  }
  return await response.json();
}

export async function getGeofences(lat: number, lon: number) {
  const response = await fetch(`${API_BASE_URL}/api/geofences?lat=${lat}&lon=${lon}`);
  if (!response.ok) {
    throw new Error(`Failed to fetch geofences (${response.status})`);
  }
  return await response.json();
}

export async function getHazardAlerts(lat: number, lon: number, date?: string) {
  let url = `${API_BASE_URL}/api/alerts?lat=${lat}&lon=${lon}`;
  if (date) url += `&date=${date}`;
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`Failed to fetch hazard alerts (${response.status})`);
  }
  return await response.json();
}

export default {
  queryORCA,
  registerUser,
  loginUser,
  getUserProfile,
  updateUserProfile,
  validateLocation,
  updateUserLocation,
  fetchMarineConditions,
  fetchOceanAnalytics,
  fetchMarineRisk,
  fetchMarineForecast,
  fetchMarineTide,
  fetchPFZDataset,
  fetchMarineBoundariesEEZ,
  fetchInternationalBoundaries,
  checkMarineBoundary,
  fetchGeofences,
  transcribeVoiceAudio,
  synthesizeVoiceAudio,
  fetchNotifications,
  markNotificationAsRead,
  markAllNotificationsAsRead,
  checkLocationSafetyAlerts,
  fetchEmergencyContacts,
  broadcastSOS,
  fetchActiveSOS,
  fetchGovernmentAnnouncements,
  fetchGovernmentAnnouncementDetails,
  publishGovernmentAnnouncement,
  fetchGovernmentDocuments,
  fetchHistoricalComparison,
  getHazardAlerts,
};

export async function fetchSavedLocation() {
  const response = await apiFetch('/api/location/current');
  if (!response.ok) throw new Error('LOCATION_UNAVAILABLE');
  return response.json();
}
export async function saveSelectedLocation(lat: number, lon: number, accuracy_m?: number) {
  const response = await apiFetch('/api/location/update', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({lat, lon, accuracy_m}) });
  if (!response.ok) throw new Error('LOCATION_SAVE_FAILED');
  return response.json();
}

export interface LiveLocationPointDTO {
  lat: number;
  lon: number;
  accuracy_m?: number | null;
  speed_mps?: number | null;
  heading_deg?: number | null;
  recorded_at: string;
}

export interface LiveLocationSessionDTO {
  is_active: boolean;
  session_id?: string | null;
  expires_at?: string | null;
  point_count: number;
  latest_point?: LiveLocationPointDTO | null;
  trail: LiveLocationPointDTO[];
}

export async function startLiveLocation(payload: {
  consent_confirmed: boolean;
  lat: number;
  lon: number;
  accuracy_m?: number | null;
  speed_mps?: number | null;
  heading_deg?: number | null;
  recorded_at?: string;
  duration_minutes?: number;
}): Promise<LiveLocationSessionDTO> {
  const response = await apiFetch('/api/location/live/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw Object.assign(new Error(formatApiDetail(err.detail, 'LIVE_START_FAILED')), {
      status: response.status,
      code: err.detail,
    });
  }
  return response.json();
}

export async function updateLiveLocation(payload: {
  session_id: string;
  lat: number;
  lon: number;
  accuracy_m?: number | null;
  speed_mps?: number | null;
  heading_deg?: number | null;
  recorded_at?: string;
}): Promise<LiveLocationSessionDTO> {
  const response = await apiFetch('/api/location/live/update', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw Object.assign(new Error(formatApiDetail(err.detail, 'LIVE_UPDATE_FAILED')), {
      status: response.status,
      code: err.detail,
    });
  }
  return response.json();
}

export async function stopLiveLocation(session_id?: string): Promise<{ stopped: boolean; stopped_at: string }> {
  const response = await apiFetch('/api/location/live/stop', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(session_id ? { session_id } : {}),
  });
  if (!response.ok) throw new Error('LIVE_STOP_FAILED');
  return response.json();
}

export async function fetchCurrentLiveLocation(): Promise<LiveLocationSessionDTO> {
  const response = await apiFetch('/api/location/live/current');
  if (!response.ok) throw new Error('LIVE_FETCH_FAILED');
  return response.json();
}

export async function updateSOSDetails(id: string, notes: string) {
  const response = await apiFetch(`/api/emergency/sos/${encodeURIComponent(id)}/details`, {method:"PATCH", headers:{"Content-Type":"application/json"}, body: JSON.stringify({notes})});
  if (!response.ok) throw new Error("SOS_DETAILS_UNAVAILABLE");
  return response.json();
}


export async function logoutSession(token: string) {
  const response = await fetch(`${API_BASE_URL}/api/auth/logout`, {
    method: 'POST', headers: { Authorization: `Bearer ${token}` }, signal: AbortSignal.timeout(10000),
  });
  if (!response.ok && response.status !== 401) throw new Error('Session revocation failed');
}


export async function fetchConversation(id: string) {
  const response = await apiFetch(`/api/conversations/${encodeURIComponent(id)}`);
  if (!response.ok) throw new Error(`Conversation unavailable (${response.status})`);
  return response.json();
}

export interface DeviceSessionInfo {
  id: string;
  device_name: string;
  user_agent: string | null;
  ip_address: string | null;
  created_at: string;
  last_seen_at: string | null;
  expires_at: string;
  current: boolean;
}

export async function fetchActiveSessions(): Promise<DeviceSessionInfo[]> {
  const response = await apiFetch('/api/auth/sessions');
  if (!response.ok) throw new Error(`Failed to load sessions (${response.status})`);
  return response.json();
}

export async function revokeSessionById(sessionId: string): Promise<void> {
  const response = await apiFetch(`/api/auth/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' });
  if (!response.ok) throw new Error(`Session revocation failed (${response.status})`);
}

export async function revokeAllSessions(): Promise<void> {
  const response = await apiFetch('/api/auth/sessions', { method: 'DELETE' });
  if (!response.ok) throw new Error(`Failed to revoke all sessions (${response.status})`);
}

export async function updateSOSStatus(sosId: string, nextStatus: 'RECEIVED' | 'RESPONDING' | 'RESOLVED') {
  const response = await apiFetch(`/api/emergency/sos/${encodeURIComponent(sosId)}/status`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status: nextStatus }),
  });
  if (!response.ok) throw new Error(`Failed to update SOS status (${response.status})`);
  const result = await response.json();
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new Event('matsya:notifications-refresh'));
  }
  return result;
}

export interface LunarTideEstimate {
  status: string;
  is_authoritative: boolean;
  reliability_tier: string;
  source: string;
  date_ist: string;
  lunar_age_days: number;
  illumination_pct: number;
  moon_phase: string;
  tidal_regime: string;
  regime_note: string;
  estimated_high_tide_windows_ist: string[];
  estimated_low_tide_windows_ist: string[];
  disclaimer: string;
}

export async function fetchLunarTideEstimate(lat: number, lon: number, date?: string): Promise<LunarTideEstimate> {
  const params = new URLSearchParams({ lat: String(lat), lon: String(lon) });
  if (date) params.set('date', date);
  const response = await fetch(`${API_BASE_URL}/api/marine/tide/lunar-estimate?${params.toString()}`, {
    signal: AbortSignal.timeout(10000),
  });
  if (!response.ok) throw new Error(`Lunar tide estimate unavailable (${response.status})`);
  return response.json();
}

export interface TripEconomicsResult {
  reliability_tier: string;
  is_navigation_clearance: boolean;
  vessel_class: string;
  vessel_label: string;
  fuel_price_inr: number;
  one_way_distance_km: number;
  round_trip_distance_km: number;
  effective_speed_kmh: number;
  sea_state_drag_factor: number;
  estimated_transit_hours: number;
  estimated_fuel_liters: number;
  estimated_fuel_cost_inr: number;
  estimated_co2_kg: number;
  pfz_guided_savings_vs_blind_search: {
    assumed_search_overhead_pct: number;
    estimated_saved_liters: number;
    estimated_saved_inr: number;
  };
  ranked_pfz_options: Array<{
    id?: string | null;
    name: string;
    one_way_km: number;
    round_trip_km: number;
    estimated_hours: number;
    estimated_fuel_liters: number;
    estimated_cost_inr: number;
  }>;
  disclaimer: string;
}

export async function calculateTripEconomics(payload: {
  origin_lat: number;
  origin_lon: number;
  vessel_class?: string;
  fuel_price_inr?: number;
  target_lat?: number;
  target_lon?: number;
  one_way_distance_km?: number;
  wave_height_m?: number;
  wind_speed_kmh?: number;
  pfz_zones?: Array<Record<string, unknown>>;
}): Promise<TripEconomicsResult> {
  const response = await fetch(`${API_BASE_URL}/api/marine/trip-economics`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal: AbortSignal.timeout(10000),
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error(`Trip economics unavailable (${response.status})`);
  return response.json();
}

export async function fetchPushConfig(): Promise<{ configured: boolean; vapid_public_key: string | null; subject?: string }> {
  const response = await fetch(`${API_BASE_URL}/api/notifications/push/config`, {
    signal: AbortSignal.timeout(8000),
  });
  if (!response.ok) throw new Error(`Push config unavailable (${response.status})`);
  return response.json();
}

export async function subscribeWebPush(subscription: { endpoint: string; keys: { p256dh: string; auth: string } }) {
  const response = await apiFetch('/api/notifications/push/subscribe', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(subscription),
  });
  if (!response.ok) throw new Error(`Web Push subscription failed (${response.status})`);
  return response.json();
}

export async function unsubscribeWebPush(endpoint: string) {
  const response = await apiFetch('/api/notifications/push/subscribe', {
    method: 'DELETE',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ endpoint }),
  });
  if (!response.ok) throw new Error(`Web Push removal failed (${response.status})`);
  return response.json();
}

export async function requestPasswordReset(emailOrPhone: string) {
  const response = await fetch(`${API_BASE_URL}/api/auth/forgot-password`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal: AbortSignal.timeout(15000),
    body: JSON.stringify({ email_or_phone: emailOrPhone }),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw Object.assign(
      new Error(formatApiDetail(err.detail, 'Password reset request failed')),
      { status: response.status, code: err.detail },
    );
  }
  return response.json();
}

export async function confirmPasswordReset(token: string, newPassword: string) {
  const response = await fetch(`${API_BASE_URL}/api/auth/reset-password`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal: AbortSignal.timeout(15000),
    body: JSON.stringify({ token, new_password: newPassword }),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new Error(formatApiDetail(err.detail, 'Password reset failed'));
  }
  return response.json();
}

export interface FeedbackSubmissionPayload {
  rating: number;
  message: string;
  contact?: string;
  page_path?: string;
  language?: string;
}

export interface FeedbackSubmissionResponse {
  id: string;
  rating: number;
  email_delivery_status: string;
  created_at: string;
  message: string;
}

export async function submitFeedback(
  payload: FeedbackSubmissionPayload,
): Promise<FeedbackSubmissionResponse> {
  const response = await apiFetch('/api/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new Error(formatApiDetail(err.detail, 'Feedback submission failed'));
  }
  return response.json();
}

export interface NotificationPreferencesResponse {
  product_emails_enabled: boolean;
  browser_chat_notifications_enabled: boolean;
  security_emails_enabled: boolean;
  transactional_emails_enabled: boolean;
  security_locked: boolean;
  transactional_locked: boolean;
}

export async function fetchNotificationPreferences(): Promise<NotificationPreferencesResponse> {
  const response = await apiFetch('/api/notifications/preferences', { method: 'GET' });
  if (!response.ok) throw new Error(`Preferences unavailable (${response.status})`);
  return response.json();
}

export async function updateNotificationPreferences(patch: {
  product_emails_enabled?: boolean;
  browser_chat_notifications_enabled?: boolean;
}): Promise<NotificationPreferencesResponse> {
  const response = await apiFetch('/api/notifications/preferences', {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(patch),
  });
  if (!response.ok) throw new Error(`Preferences update failed (${response.status})`);
  return response.json();
}
