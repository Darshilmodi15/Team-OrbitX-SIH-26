import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiFetch, updateUserLocation } from "@/services/api";
import { useOptionalLiveLocation } from "@/lib/orca/live-location";
import { BOAT_SIMULATION_ROUTES, type BoatRouteId } from "@/lib/orca/boat-simulation";
import { useMarineSnapshot } from "@/lib/orca/snapshot";
import { useSession } from "@/lib/orca/session";

export function DemoControls() {
  const { setLocation, token } = useSession();
  const { demoScenario, setDemoScenario } = useMarineSnapshot();
  const live = useOptionalLiveLocation();
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const { data } = useQuery({
    queryKey: ["demo-scenarios"],
    queryFn: async () => {
      const response = await apiFetch("/api/marine/demo-scenarios");
      if (!response.ok) throw new Error("Demo configuration unavailable");
      return response.json() as Promise<Record<string, { name: string; lat: number; lon: number }>>;
    },
    staleTime: Infinity,
    retry: false,
  });
  const hasScenarios = !!data && Object.keys(data).length > 0;
  if (!hasScenarios && !live?.canUseSimulation) return null;
  async function select(id: string) {
    if (!id) {
      setDemoScenario("");
      return;
    }
    const scenario = data?.[id];
    if (!scenario) return;
    setBusy(true);
    setError("");
    try {
      const saved = await updateUserLocation(
        scenario.lat,
        scenario.lon,
        undefined,
        token ?? undefined,
      );
      setLocation({
        coords: { lat: scenario.lat, lon: scenario.lon },
        label: scenario.name,
        area: "coastal",
        source: "manual",
        distanceToCoastKm: saved.distance_to_coast_km,
      });
      setDemoScenario(id);
    } catch {
      setError("Could not select the demonstration location. Please retry.");
    } finally {
      setBusy(false);
    }
  }
  const activeRoute: BoatRouteId =
    demoScenario in BOAT_SIMULATION_ROUTES ? (demoScenario as BoatRouteId) : "veraval";
  return (
    <section className="min-w-0 max-w-full space-y-2 rounded-xl border border-amber-500/50 bg-card p-3 text-sm">
      {hasScenarios && data && (
        <>
          <label className="flex min-w-0 flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center sm:gap-3">
            <span className="font-medium">Demonstration controls</span>
            <select
              className="w-full min-w-0 max-w-full truncate rounded border border-input bg-background p-2 text-xs sm:w-auto sm:text-sm"
              value={demoScenario}
              disabled={busy}
              onChange={(e) => void select(e.target.value)}
            >
              <option value="">Real provider data only</option>
              {Object.entries(data).map(([id, scenario]) => (
                <option key={id} value={id}>
                  {scenario.name} · allow illustrative fallback
                </option>
              ))}
            </select>
          </label>
          <p className="break-words text-xs text-muted-foreground">
            Real data is preferred. Selecting a scenario allows a labelled illustrative dataset when
            the live snapshot is incomplete.
          </p>
        </>
      )}
      {live?.canUseSimulation && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2">
          <div className="min-w-0 text-xs">
            <span className="font-semibold text-amber-700 dark:text-amber-300">
              Boat track simulation
            </span>
            <span className="ml-1.5 text-muted-foreground">
              (Simulation, not live — SOS recording is disabled while active)
            </span>
          </div>
          <button
            type="button"
            onClick={() =>
              live.isSimulating ? live.stopSimulation() : live.startSimulation(activeRoute)
            }
            className="min-h-9 shrink-0 cursor-pointer rounded-md border border-amber-500/50 bg-amber-500/15 px-3 text-xs font-semibold text-amber-900 hover:bg-amber-500/25 dark:text-amber-200"
          >
            {live.isSimulating ? "Stop simulation" : "Start boat simulation"}
          </button>
        </div>
      )}
      {error && (
        <p role="alert" className="mt-1 break-words text-xs text-destructive">
          {error}
        </p>
      )}
    </section>
  );
}
