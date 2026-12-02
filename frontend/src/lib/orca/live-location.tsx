import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  apiFetch,
  startLiveLocation,
  stopLiveLocation,
  updateLiveLocation,
} from "@/services/api";
import {
  BOAT_SIMULATION_ROUTES,
  isDemoAccount,
  sampleBoatTrackStep,
  type BoatRouteId,
} from "./boat-simulation";
import { haversineKm, type Coords } from "./geo";
import {
  mapGeolocationError,
  positionToGpsFix,
  type GpsFix,
} from "./location-share";
import { useSession } from "./session";

export const LIVE_SYNC_INTERVAL_MS = 15_000;
export const SIMULATION_TICK_MS = 2_000;
const MIN_MOVE_SYNC_KM = 0.015; // 15 metres
const MIN_MOVE_SYNC_GAP_MS = 5_000;

export interface LiveLocationContextValue {
  isLiveSharing: boolean;
  isStartingLive: boolean;
  liveSessionId: string | null;
  liveExpiresAt: string | null;
  liveFix: GpsFix | null;
  liveTrail: Coords[];
  livePointCount: number;
  lastSyncedAt: number | null;
  liveError: string | null;
  startLiveSharing: (options: {
    consentConfirmed: boolean;
    durationMinutes?: number;
  }) => Promise<boolean>;
  stopLiveSharing: () => Promise<void>;
  // Part C3: Simulation mode for demo accounts (strictly isolated from real SOS)
  canUseSimulation: boolean;
  isSimulating: boolean;
  simulationRouteId: BoatRouteId;
  simulationRouteName: string;
  simulationFix: GpsFix | null;
  simulationTrail: Coords[];
  simulationProgressPct: number;
  startSimulation: (routeId?: BoatRouteId) => void;
  stopSimulation: () => void;
}

const LiveLocationContext = createContext<LiveLocationContextValue | null>(null);

export function LiveLocationProvider({ children }: { children: ReactNode }) {
  const { user } = useSession();
  const [isLiveSharing, setIsLiveSharing] = useState(false);
  const [isStartingLive, setIsStartingLive] = useState(false);
  const [liveSessionId, setLiveSessionId] = useState<string | null>(null);
  const [liveExpiresAt, setLiveExpiresAt] = useState<string | null>(null);
  const [liveFix, setLiveFix] = useState<GpsFix | null>(null);
  const [liveTrail, setLiveTrail] = useState<Coords[]>([]);
  const [livePointCount, setLivePointCount] = useState(0);
  const [lastSyncedAt, setLastSyncedAt] = useState<number | null>(null);
  const [liveError, setLiveError] = useState<string | null>(null);

  // Simulation mode state (C3)
  const [serverDemoEnabled, setServerDemoEnabled] = useState(false);
  const [isSimulating, setIsSimulating] = useState(false);
  const [simulationRouteId, setSimulationRouteId] = useState<BoatRouteId>("veraval");
  const [simulationFix, setSimulationFix] = useState<GpsFix | null>(null);
  const [simulationTrail, setSimulationTrail] = useState<Coords[]>([]);
  const [simulationProgressPct, setSimulationProgressPct] = useState(0);

  const watchIdRef = useRef<number | null>(null);
  const heartbeatRef = useRef<number | null>(null);
  const simTimerRef = useRef<number | null>(null);
  const simStepRef = useRef<number>(0);
  const sessionIdRef = useRef<string | null>(null);
  const expiresAtRef = useRef<number | null>(null);
  const latestFixRef = useRef<GpsFix | null>(null);
  const lastSyncedFixRef = useRef<GpsFix | null>(null);
  const lastSyncTimeRef = useRef<number>(0);
  const syncInFlightRef = useRef(false);
  const activeRunIdRef = useRef(0);

  const canUseSimulation = Boolean(user) && (isDemoAccount(user) || serverDemoEnabled);

  // Check once per signed-in user if backend DEMO_MODE is active
  useEffect(() => {
    if (!user || isDemoAccount(user)) {
      return;
    }
    let cancelled = false;
    void apiFetch("/api/marine/demo-scenarios")
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!cancelled && data && typeof data === "object" && Object.keys(data).length > 0) {
          setServerDemoEnabled(true);
        }
      })
      .catch(() => {
        /* ignore when offline or mocked */
      });
    return () => {
      cancelled = true;
    };
  }, [user]);

  const clearTimersAndWatch = useCallback(() => {
    if (
      watchIdRef.current !== null &&
      typeof navigator !== "undefined" &&
      navigator.geolocation?.clearWatch
    ) {
      navigator.geolocation.clearWatch(watchIdRef.current);
    }
    watchIdRef.current = null;
    if (heartbeatRef.current !== null) {
      window.clearInterval(heartbeatRef.current);
      heartbeatRef.current = null;
    }
  }, []);

  const stopSimulation = useCallback(() => {
    if (simTimerRef.current !== null) {
      window.clearInterval(simTimerRef.current);
      simTimerRef.current = null;
    }
    simStepRef.current = 0;
    setIsSimulating(false);
    setSimulationFix(null);
    setSimulationTrail([]);
    setSimulationProgressPct(0);
  }, []);

  const stopLiveSharing = useCallback(async () => {
    activeRunIdRef.current += 1;
    clearTimersAndWatch();
    const currentSession = sessionIdRef.current;
    sessionIdRef.current = null;
    expiresAtRef.current = null;
    syncInFlightRef.current = false;

    setIsLiveSharing(false);
    setIsStartingLive(false);
    setLiveSessionId(null);
    setLiveExpiresAt(null);
    setLivePointCount(0);

    if (currentSession) {
      try {
        await stopLiveLocation(currentSession);
      } catch {
        // Best-effort server stop; local watcher is already cleared
      }
    }
  }, [clearTimersAndWatch]);

  const startSimulation = useCallback(
    (routeId: BoatRouteId = simulationRouteId) => {
      // Strictly mutually exclusive: stop real live sharing before starting simulation
      if (sessionIdRef.current || watchIdRef.current !== null) {
        void stopLiveSharing();
      }
      if (simTimerRef.current !== null) {
        window.clearInterval(simTimerRef.current);
        simTimerRef.current = null;
      }

      const activeRoute: BoatRouteId = routeId in BOAT_SIMULATION_ROUTES ? routeId : "veraval";
      setSimulationRouteId(activeRoute);
      simStepRef.current = 0;

      const initial = sampleBoatTrackStep(activeRoute, 0, Date.now());
      setSimulationFix(initial.fix);
      setSimulationTrail([{ lat: initial.fix.lat, lon: initial.fix.lon }]);
      setSimulationProgressPct(initial.progressPct);
      setIsSimulating(true);

      simTimerRef.current = window.setInterval(() => {
        simStepRef.current += 1;
        const sample = sampleBoatTrackStep(activeRoute, simStepRef.current, Date.now());
        setSimulationFix(sample.fix);
        setSimulationProgressPct(sample.progressPct);
        setSimulationTrail((prev) => [
          ...prev.slice(-49),
          { lat: sample.fix.lat, lon: sample.fix.lon },
        ]);
      }, SIMULATION_TICK_MS);
    },
    [simulationRouteId, stopLiveSharing],
  );

  // Stop live tracking and simulation immediately when user signs out or provider unmounts
  useEffect(() => {
    if (!user) {
      if (sessionIdRef.current || watchIdRef.current !== null) {
        void stopLiveSharing();
      }
      if (simTimerRef.current !== null) {
        stopSimulation();
      }
    }
  }, [user, stopLiveSharing, stopSimulation]);

  useEffect(() => {
    return () => {
      clearTimersAndWatch();
      if (simTimerRef.current !== null) {
        window.clearInterval(simTimerRef.current);
        simTimerRef.current = null;
      }
    };
  }, [clearTimersAndWatch]);

  const pushUpdate = useCallback(
    async (fix: GpsFix, runId: number, force = false) => {
      const sid = sessionIdRef.current;
      if (!sid || syncInFlightRef.current || runId !== activeRunIdRef.current) return;

      const now = Date.now();
      if (expiresAtRef.current && now >= expiresAtRef.current) {
        setLiveError("Live sharing ended automatically because the sharing window expired.");
        await stopLiveSharing();
        return;
      }

      if (!force) {
        const elapsed = now - lastSyncTimeRef.current;
        const movedKm = lastSyncedFixRef.current
          ? haversineKm(
              { lat: lastSyncedFixRef.current.lat, lon: lastSyncedFixRef.current.lon },
              { lat: fix.lat, lon: fix.lon },
            )
          : Infinity;
        const dueByTime = elapsed >= LIVE_SYNC_INTERVAL_MS;
        const dueByMove = movedKm >= MIN_MOVE_SYNC_KM && elapsed >= MIN_MOVE_SYNC_GAP_MS;
        if (!dueByTime && !dueByMove) return;
      }

      syncInFlightRef.current = true;
      try {
        const updated = await updateLiveLocation({
          session_id: sid,
          lat: fix.lat,
          lon: fix.lon,
          accuracy_m: fix.accuracyM,
          speed_mps: fix.speedMps,
          heading_deg: fix.headingDeg,
          recorded_at: new Date(fix.timestamp).toISOString(),
        });
        if (runId !== activeRunIdRef.current) return;
        lastSyncTimeRef.current = Date.now();
        lastSyncedFixRef.current = fix;
        setLastSyncedAt(lastSyncTimeRef.current);
        setLivePointCount(updated.point_count);
        setLiveError(null);
      } catch (err: any) {
        if (runId !== activeRunIdRef.current) return;
        if (err?.status === 410 || err?.code === "LIVE_SESSION_EXPIRED") {
          setLiveError("Live sharing ended because the sharing window expired.");
          await stopLiveSharing();
        } else {
          setLiveError("Could not sync latest live point — retrying on next GPS update.");
        }
      } finally {
        syncInFlightRef.current = false;
      }
    },
    [stopLiveSharing],
  );

  const startLiveSharing = useCallback(
    async (options: { consentConfirmed: boolean; durationMinutes?: number }) => {
      if (!options.consentConfirmed) {
        setLiveError("Please confirm live location sharing consent before starting.");
        return false;
      }
      if (typeof navigator === "undefined" || !navigator.geolocation?.watchPosition) {
        setLiveError(mapGeolocationError(null).message);
        return false;
      }

      // Stop simulation mode if active so live and simulated positions never mix
      stopSimulation();

      clearTimersAndWatch();
      const runId = ++activeRunIdRef.current;
      const durationMinutes = options.durationMinutes ?? 120;
      setIsStartingLive(true);
      setLiveError(null);
      setLiveTrail([]);
      setLivePointCount(0);
      sessionIdRef.current = null;
      expiresAtRef.current = null;
      latestFixRef.current = null;
      lastSyncedFixRef.current = null;
      lastSyncTimeRef.current = 0;

      return new Promise<boolean>((resolve) => {
        let settled = false;
        const finishStart = (ok: boolean) => {
          if (settled) return;
          settled = true;
          setIsStartingLive(false);
          resolve(ok);
        };

        watchIdRef.current = navigator.geolocation.watchPosition(
          (position) => {
            if (runId !== activeRunIdRef.current) return;
            const fix = positionToGpsFix(position);
            latestFixRef.current = fix;
            setLiveFix(fix);
            setLiveTrail((prev) => {
              const last = prev[prev.length - 1];
              if (
                last &&
                Math.abs(last.lat - fix.lat) < 1e-6 &&
                Math.abs(last.lon - fix.lon) < 1e-6
              ) {
                return prev;
              }
              return [...prev.slice(-49), { lat: fix.lat, lon: fix.lon }];
            });

            if (!sessionIdRef.current) {
              if (syncInFlightRef.current) return;
              syncInFlightRef.current = true;
              void startLiveLocation({
                consent_confirmed: true,
                lat: fix.lat,
                lon: fix.lon,
                accuracy_m: fix.accuracyM,
                speed_mps: fix.speedMps,
                heading_deg: fix.headingDeg,
                recorded_at: new Date(fix.timestamp).toISOString(),
                duration_minutes: durationMinutes,
              })
                .then((res) => {
                  if (runId !== activeRunIdRef.current) return;
                  sessionIdRef.current = res.session_id ?? null;
                  expiresAtRef.current = res.expires_at ? Date.parse(res.expires_at) : null;
                  lastSyncTimeRef.current = Date.now();
                  lastSyncedFixRef.current = fix;
                  setLiveSessionId(res.session_id ?? null);
                  setLiveExpiresAt(res.expires_at ?? null);
                  setLivePointCount(res.point_count);
                  setLastSyncedAt(lastSyncTimeRef.current);
                  setIsLiveSharing(true);
                  setLiveError(null);

                  heartbeatRef.current = window.setInterval(() => {
                    if (runId !== activeRunIdRef.current) return;
                    if (expiresAtRef.current && Date.now() >= expiresAtRef.current) {
                      setLiveError("Live sharing ended automatically because the sharing window expired.");
                      void stopLiveSharing();
                      return;
                    }
                    if (latestFixRef.current) {
                      void pushUpdate(latestFixRef.current, runId, false);
                    }
                  }, LIVE_SYNC_INTERVAL_MS);

                  finishStart(true);
                })
                .catch((err: any) => {
                  if (runId !== activeRunIdRef.current) return;
                  clearTimersAndWatch();
                  setIsLiveSharing(false);
                  setLiveError(err?.message || "Could not start live location sharing on the server.");
                  finishStart(false);
                })
                .finally(() => {
                  syncInFlightRef.current = false;
                });
              return;
            }

            void pushUpdate(fix, runId, false);
          },
          (err) => {
            if (runId !== activeRunIdRef.current) return;
            const mapped = mapGeolocationError(err);
            setLiveError(mapped.message);
            if (!sessionIdRef.current) {
              clearTimersAndWatch();
              setIsLiveSharing(false);
              finishStart(false);
            }
          },
          {
            enableHighAccuracy: true,
            timeout: 15_000,
            maximumAge: 0,
          },
        );
      });
    },
    [clearTimersAndWatch, pushUpdate, stopLiveSharing, stopSimulation],
  );

  const value = useMemo<LiveLocationContextValue>(
    () => ({
      isLiveSharing,
      isStartingLive,
      liveSessionId,
      liveExpiresAt,
      liveFix,
      liveTrail,
      livePointCount,
      lastSyncedAt,
      liveError,
      startLiveSharing,
      stopLiveSharing,
      canUseSimulation,
      isSimulating,
      simulationRouteId,
      simulationRouteName: BOAT_SIMULATION_ROUTES[simulationRouteId].name,
      simulationFix,
      simulationTrail,
      simulationProgressPct,
      startSimulation,
      stopSimulation,
    }),
    [
      isLiveSharing,
      isStartingLive,
      liveSessionId,
      liveExpiresAt,
      liveFix,
      liveTrail,
      livePointCount,
      lastSyncedAt,
      liveError,
      startLiveSharing,
      stopLiveSharing,
      canUseSimulation,
      isSimulating,
      simulationRouteId,
      simulationFix,
      simulationTrail,
      simulationProgressPct,
      startSimulation,
      stopSimulation,
    ],
  );

  return (
    <LiveLocationContext.Provider value={value}>
      {children}
    </LiveLocationContext.Provider>
  );
}

export function useOptionalLiveLocation(): LiveLocationContextValue | null {
  return useContext(LiveLocationContext);
}

export function useLiveLocation(): LiveLocationContextValue {
  const ctx = useContext(LiveLocationContext);
  if (!ctx) {
    throw new Error("useLiveLocation must be used inside LiveLocationProvider");
  }
  return ctx;
}
