import { clearMarineCaches } from "./marine-cache";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, useRef, type ReactNode } from "react";
import { logoutSession, getUserProfile, fetchSavedLocation, loginGoogle, loginUser, registerUser, verifyEmailOtp, updateUserProfile, setAuthFailureHandler } from "@/services/api";
import type { LocationInfo, OrcaUser, VesselClass } from "./types";

const SESSION_TOKEN_KEY = "orca.auth.session";
const VESSEL_CLASS_KEY = "orca.vessel_class";
type Credentials = { contact: string; password: string; remember: boolean };
type Registration = {
  name: string;
  email: string;
  mobileNumber: string;
  password: string;
  remember: boolean;
  preferredLanguage?: string;
};
export type RegisterOutcome =
  | { verificationRequired: true; email: string; resendCooldownSeconds: number; message: string }
  | { verificationRequired: false; user: OrcaUser };
type VerifyEmailInput = { email: string; code: string; remember: boolean };
type SessionValue = { sessionExpired: boolean; user: OrcaUser | null; location: LocationInfo | null; ready: boolean; sessionError: boolean; retrySession: () => void; locationReady: boolean; token: string | null;
  signInGoogle: (credential: string, remember: boolean, language?: string) => Promise<OrcaUser>;
  signIn: (input: Credentials) => Promise<OrcaUser>;
  register: (input: Registration) => Promise<RegisterOutcome>;
  verifyEmail: (input: VerifyEmailInput) => Promise<OrcaUser>;
  signOut: (redirectUrl?: string) => Promise<void>; setLocation: (loc: LocationInfo | null) => void;
  setVesselClass: (vesselClass: VesselClass) => Promise<void> };
const SessionContext = createContext<SessionValue | null>(null);
function readToken() {
  try {
    const s = sessionStorage.getItem(SESSION_TOKEN_KEY);
    if (s) return s;
    const l = localStorage.getItem(SESSION_TOKEN_KEY);
    if (l) {
      sessionStorage.setItem(SESSION_TOKEN_KEY, l);
      return l;
    }
  } catch {
    return null;
  }
  return null;
}
function mapUser(raw: any): OrcaUser {
  const role = raw.role === "GOVERNMENT" ? "government" : raw.role === "SUPER_ADMIN" ? "admin" : "user";
  let storedVessel: VesselClass | null = raw.vessel_class || null;
  if (!storedVessel) {
    try {
      const local = localStorage.getItem(VESSEL_CLASS_KEY) as VesselClass | null;
      if (local) storedVessel = local;
    } catch { /* ignore */ }
  }
  return {
    id: raw.id,
    name: raw.name,
    email: raw.email ?? null,
    mobileNumber: raw.mobile_number ?? null,
    emailVerified: Boolean(raw.email_verified),
    phoneVerified: Boolean(raw.phone_verified),
    operationalRegion: raw.operational_region,
    vesselClass: storedVessel,
    contact: raw.email || raw.mobile_number || "",
    role,
  };
}
export function SessionProvider({ children }: { children: ReactNode }) {
  const [sessionExpired, setSessionExpired] = useState(false);
  const [sessionError, setSessionError] = useState(false);
  const [retryVersion, setRetryVersion] = useState(0);
  const [user, setUser] = useState<OrcaUser | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const locationVersion = useRef(0);
  const authVersion = useRef(0);
  const [locationReady, setLocationReady] = useState(false);
  const [location, setLocationState] = useState<LocationInfo | null>(null);
  const [ready, setReady] = useState(() => !readToken());
  const userId = user?.id;
  const userRole = user?.role;

  const retrySession = useCallback(() => {
    setSessionError(false);
    if (readToken()) setReady(false);
    setLocationReady(false);
    setRetryVersion((v) => v + 1);
  }, []);
  const clearSession = useCallback((failedToken?: string) => {
    clearMarineCaches();
    authVersion.current++;
    locationVersion.current++;
    setSessionError(false);
    setLocationReady(true);
    setUser(null);
    setToken(null);
    setLocationState(null);
    try {
      sessionStorage.removeItem(SESSION_TOKEN_KEY);
      if (!failedToken || localStorage.getItem(SESSION_TOKEN_KEY) === failedToken) {
        localStorage.removeItem(SESSION_TOKEN_KEY);
      }
      localStorage.removeItem("orca.user");
      localStorage.removeItem("orca.auth.token");
      localStorage.removeItem("orca.location");
      localStorage.removeItem("orca.chat.threads.v2");
      localStorage.removeItem("orca_assistant_threads_v1");
      localStorage.removeItem("orca_analytics_events");
      localStorage.removeItem("orca_current_user");
      localStorage.removeItem("orca_auth_token");
    } catch {
      /* ignore storage errors */
    }
  }, []);
  useEffect(() => {
    setAuthFailureHandler((failedToken) => {setSessionExpired(true); clearSession(failedToken);});
    const savedToken = readToken();
    let cancelled = false;
    const version = authVersion.current;
    if (!savedToken) { return () => { cancelled = true; setAuthFailureHandler(null); }; }
    let didError = false;
    getUserProfile(savedToken).then(raw => {
      if (cancelled || version !== authVersion.current) return;
      setLocationReady(false); setToken(savedToken); setUser(mapUser(raw));
    }).catch((error) => {
      didError = true;
      if (!cancelled && version === authVersion.current) {
        if (error?.status === 401) { setSessionExpired(true); clearSession(savedToken); }
        else setSessionError(true);
      }
    }).finally(() => {
      if (!cancelled && !didError) setReady(true);
      else if (!cancelled && didError && version === authVersion.current) setReady(true);
    });
    return () => { cancelled = true; setAuthFailureHandler(null); };
  }, [clearSession, retryVersion]);
  useEffect(() => {
    if (!userId || !token || userRole === "admin") return;
    const version = ++locationVersion.current;
    let cancelled = false;
    let didError = false;
    Promise.resolve().then(() => {
      if (!cancelled && version === locationVersion.current) setLocationReady(false);
    });
    fetchSavedLocation().then(raw => {
      if (cancelled || version !== locationVersion.current) return;
      setLocationState(raw?.is_coastal_supported ? { coords: { lat: raw.lat, lon: raw.lon }, label: `${raw.lat}, ${raw.lon}`, admin: raw.coastal_region, distanceToCoastKm: raw.distance_to_coast_km, area: "coastal", source: "manual" } : null);
    }).catch(() => {
      didError = true;
      if (!cancelled && version === locationVersion.current) setSessionError(true);
    }).finally(() => {
      if (!cancelled && !didError && version === locationVersion.current) setLocationReady(true);
    });
    return () => { cancelled = true; };
  }, [userId, userRole, token, retryVersion]);
  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (event.key !== SESSION_TOKEN_KEY) return;
      if (!event.newValue) {
        setSessionExpired(false);
        clearSession();
      } else if (event.newValue !== token) {
        try { sessionStorage.setItem(SESSION_TOKEN_KEY, event.newValue); } catch { /* ignore */ }
        setSessionExpired(false);
        setRetryVersion((v) => v + 1);
      }
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, [clearSession, token]);
  const signOut = useCallback(async (redirectUrl?: string) => {
    const savedToken = readToken();
    authVersion.current++;
    locationVersion.current++;
    setSessionExpired(false);
    setSessionError(false);
    if (savedToken && (typeof navigator === "undefined" || navigator.onLine !== false)) {
      await Promise.race([
        logoutSession(savedToken).catch(() => {}),
        new Promise((resolve) => setTimeout(resolve, 1500)),
      ]);
    }
    clearSession();
    if (typeof window !== "undefined" && redirectUrl && window.location.pathname !== redirectUrl) {
      window.location.assign(redirectUrl);
    }
  }, [clearSession]);
  const establish = useCallback((result: any, remember: boolean) => {
    clearMarineCaches();
    setSessionExpired(false);
    setSessionError(false);
    authVersion.current++;
    locationVersion.current++;
    const next = mapUser(result.user);
    setReady(true);
    setLocationReady(next.role === "admin");
    try {
      localStorage.removeItem("orca.auth.token");
      localStorage.removeItem("orca.user");
      localStorage.removeItem("orca.location");
      localStorage.removeItem("orca_assistant_threads_v1");
      localStorage.removeItem("orca_analytics_events");
      localStorage.removeItem("orca_current_user");
      localStorage.removeItem("orca_auth_token");
      sessionStorage.setItem(SESSION_TOKEN_KEY, result.access_token);
      if (remember) {
        localStorage.setItem(SESSION_TOKEN_KEY, result.access_token);
      } else localStorage.removeItem(SESSION_TOKEN_KEY);
    } catch {
      /* ignore storage error */
    }
    setLocationState(null);
    setToken(result.access_token);
    setUser(next);
    return next;
  }, []);
  const signIn = useCallback(async ({ contact, password, remember }: Credentials) => establish(await loginUser(contact, password), remember), [establish]);
  const signInGoogle = useCallback(async (credential: string, remember: boolean, language = "en") => establish(await loginGoogle(credential, language), remember), [establish]);
  const register = useCallback(async ({ email, mobileNumber, password, remember, name, preferredLanguage }: Registration): Promise<RegisterOutcome> => {
    const result = await registerUser({
      name,
      email,
      mobile_number: mobileNumber,
      password,
      preferred_language: preferredLanguage || "en",
    });
    if (result?.verification_required || !result?.access_token) {
      return {
        verificationRequired: true,
        email: result?.email || email,
        resendCooldownSeconds: typeof result?.resend_cooldown_seconds === "number" ? result.resend_cooldown_seconds : 60,
        message: result?.message || "Enter the 6-digit verification code sent to your email.",
      };
    }
    return { verificationRequired: false, user: establish(result, remember) };
  }, [establish]);
  const verifyEmail = useCallback(async ({ email, code, remember }: VerifyEmailInput) => establish(await verifyEmailOtp(email, code), remember), [establish]);
  const setLocation = useCallback((loc: LocationInfo | null) => { locationVersion.current++; setLocationState(loc); setLocationReady(true); }, []);
  const setVesselClass = useCallback(async (vesselClass: VesselClass) => {
    try { localStorage.setItem(VESSEL_CLASS_KEY, vesselClass); } catch { /* ignore */ }
    setUser((prev) => (prev ? { ...prev, vesselClass } : prev));
    if (token) {
      try {
        const updated = await updateUserProfile({ vessel_class: vesselClass }, token);
        if (updated) setUser((prev) => (prev ? { ...prev, vesselClass: updated.vessel_class || vesselClass } : prev));
      } catch {
        /* local preference saved even if network unavailable */
      }
    }
  }, [token]);
  const effectiveLocationReady = userRole === "admin" ? true : locationReady;
  const value = useMemo(() => ({ sessionExpired, user, token, location, ready, sessionError, retrySession, locationReady: effectiveLocationReady, signIn, signInGoogle, register, verifyEmail, signOut, setLocation, setVesselClass }), [sessionExpired, user, token, location, ready, sessionError, retrySession, effectiveLocationReady, signIn, signInGoogle, register, verifyEmail, signOut, setLocation, setVesselClass]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
export function useSession() { const ctx = useContext(SessionContext); if (!ctx) throw new Error("useSession must be used inside SessionProvider"); return ctx; }
