import type { Coords } from "./geo";
import type { GpsFix } from "./location-share";
import type { OrcaUser } from "./types";

export type BoatRouteId = "veraval" | "mumbai" | "surat";

interface Waypoint {
  lat: number;
  lon: number;
  speedMps: number;
  accuracyM: number;
}

export interface BoatRouteDefinition {
  id: BoatRouteId;
  name: string;
  vesselLabel: string;
  waypoints: readonly Waypoint[];
}

export const BOAT_SIMULATION_ROUTES: Record<BoatRouteId, BoatRouteDefinition> = {
  veraval: {
    id: "veraval",
    name: "Veraval Port offshore track",
    vesselLabel: "Simulated Fishing Boat (Veraval)",
    waypoints: [
      { lat: 20.8992, lon: 70.3712, speedMps: 3.1, accuracyM: 9 },
      { lat: 20.8845, lon: 70.3518, speedMps: 4.2, accuracyM: 11 },
      { lat: 20.8610, lon: 70.3245, speedMps: 4.8, accuracyM: 14 },
      { lat: 20.8342, lon: 70.2950, speedMps: 5.1, accuracyM: 12 },
      { lat: 20.8125, lon: 70.2680, speedMps: 4.6, accuracyM: 15 },
      { lat: 20.8240, lon: 70.2410, speedMps: 3.8, accuracyM: 10 },
      { lat: 20.8515, lon: 70.2640, speedMps: 4.5, accuracyM: 13 },
      { lat: 20.8780, lon: 70.3120, speedMps: 4.9, accuracyM: 11 },
      { lat: 20.8940, lon: 70.3540, speedMps: 3.5, accuracyM: 8 },
    ],
  },
  mumbai: {
    id: "mumbai",
    name: "Mumbai Sassoon Dock coastal track",
    vesselLabel: "Simulated Fishing Boat (Mumbai)",
    waypoints: [
      { lat: 18.9125, lon: 72.8260, speedMps: 3.0, accuracyM: 8 },
      { lat: 18.8980, lon: 72.7980, speedMps: 4.1, accuracyM: 12 },
      { lat: 18.8760, lon: 72.7620, speedMps: 4.9, accuracyM: 14 },
      { lat: 18.8520, lon: 72.7280, speedMps: 5.2, accuracyM: 16 },
      { lat: 18.8680, lon: 72.7050, speedMps: 4.4, accuracyM: 13 },
      { lat: 18.8920, lon: 72.7420, speedMps: 4.7, accuracyM: 11 },
      { lat: 18.9080, lon: 72.7900, speedMps: 3.6, accuracyM: 9 },
    ],
  },
  surat: {
    id: "surat",
    name: "Surat / Hazira offshore track",
    vesselLabel: "Simulated Fishing Boat (Hazira)",
    waypoints: [
      { lat: 21.0950, lon: 72.6420, speedMps: 3.2, accuracyM: 10 },
      { lat: 21.0720, lon: 72.6080, speedMps: 4.3, accuracyM: 13 },
      { lat: 21.0440, lon: 72.5720, speedMps: 4.8, accuracyM: 15 },
      { lat: 21.0210, lon: 72.5480, speedMps: 4.2, accuracyM: 12 },
      { lat: 21.0480, lon: 72.5640, speedMps: 4.6, accuracyM: 11 },
      { lat: 21.0810, lon: 72.6120, speedMps: 3.7, accuracyM: 9 },
    ],
  },
};

const SUB_STEPS_PER_LEG = 4;

export function computeBearingDegrees(from: Coords, to: Coords): number {
  const lat1 = (from.lat * Math.PI) / 180;
  const lat2 = (to.lat * Math.PI) / 180;
  const dLon = ((to.lon - from.lon) * Math.PI) / 180;
  const y = Math.sin(dLon) * Math.cos(lat2);
  const x =
    Math.cos(lat1) * Math.sin(lat2) -
    Math.sin(lat1) * Math.cos(lat2) * Math.cos(dLon);
  return ((Math.atan2(y, x) * 180) / Math.PI + 360) % 360;
}

export function totalSimulationSteps(routeId: BoatRouteId): number {
  const pts = BOAT_SIMULATION_ROUTES[routeId].waypoints;
  return Math.max(1, (pts.length - 1) * SUB_STEPS_PER_LEG);
}

/**
 * Compute a deterministic, realistic coastal boat GPS sample along the selected route.
 * Wraps smoothly so long demonstrations loop continuously.
 */
export function sampleBoatTrackStep(
  routeId: BoatRouteId,
  stepIndex: number,
  nowMs = Date.now(),
): { fix: GpsFix; progressPct: number } {
  const route = BOAT_SIMULATION_ROUTES[routeId];
  const pts = route.waypoints;
  const totalSteps = totalSimulationSteps(routeId);
  const wrappedStep = ((stepIndex % totalSteps) + totalSteps) % totalSteps;
  const legIdx = Math.min(pts.length - 2, Math.floor(wrappedStep / SUB_STEPS_PER_LEG));
  const frac = (wrappedStep % SUB_STEPS_PER_LEG) / SUB_STEPS_PER_LEG;

  const start = pts[legIdx]!;
  const end = pts[legIdx + 1]!;
  const lat = start.lat + (end.lat - start.lat) * frac;
  const lon = start.lon + (end.lon - start.lon) * frac;
  const speedMps = Number((start.speedMps + (end.speedMps - start.speedMps) * frac).toFixed(1));
  // Deterministic small realistic accuracy variation (7 m – 18 m)
  const accuracyDelta = ((wrappedStep * 3) % 5) - 2;
  const accuracyM = Math.max(6, Math.round(start.accuracyM + accuracyDelta));
  const headingDeg = Math.round(computeBearingDegrees(start, end));

  return {
    fix: {
      lat,
      lon,
      accuracyM,
      speedMps,
      headingDeg,
      timestamp: nowMs,
    },
    progressPct: Math.round((wrappedStep / totalSteps) * 100),
  };
}

const DEMO_EMAILS = new Set([
  "fisherman@matsya.app",
  "officer@matsya.app",
  "admin@matsya.app",
]);

export function isDemoAccount(user: OrcaUser | null | undefined): boolean {
  if (!user) return false;
  if (user.id.startsWith("USR-DEMO-")) return true;
  const email = (user.email || user.contact || "").trim().toLowerCase();
  if (!email) return false;
  if (DEMO_EMAILS.has(email)) return true;
  return email.startsWith("demo@") || email.includes("+demo@");
}
