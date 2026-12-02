import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  Check,
  Compass,
  Copy,
  Crosshair,
  ExternalLink,
  Gauge,
  Info,
  Map as MapIcon,
  MapPin,
  MessageCircle,
  MessageSquare,
  Navigation,
  PhoneCall,
  Play,
  Radio,
  RefreshCw,
  Share2,
  Ship,
  Square,
} from "lucide-react";
import { AppShell } from "@/components/orca/AppShell";
import EmergencySOSModal from "@/components/EmergencySOSModal";
import { SEO } from "@/components/SEO";
import { BOAT_SIMULATION_ROUTES, type BoatRouteId } from "@/lib/orca/boat-simulation";
import { useI18n } from "@/lib/orca/i18n";
import { useOptionalLiveLocation } from "@/lib/orca/live-location";
import { useSession } from "@/lib/orca/session";
import { getEmergencyServices } from "@/lib/orca/reference";
import { incidentCopy } from "@/lib/orca/incident-copy";
import {
  buildLocationSharePayload,
  evaluateFixQuality,
  formatAccuracyMeters,
  formatFixAge,
  formatFixTimestamp,
  formatHeadingReadout,
  formatPreciseCoords,
  formatSpeedReadout,
  mapGeolocationError,
  requestHighAccuracyGpsFix,
  type GeolocationErrorInfo,
  type GpsFix,
} from "@/lib/orca/location-share";

type EmergencyTarget = {
  lat: number;
  lon: number;
  name?: string;
  source: "selected" | "gps";
  accuracyM?: number | null;
  locationTimestamp?: string | null;
};

export default function ServicesPage() {
  const { lang, t } = useI18n();
  const { user, location } = useSession();
  const live = useOptionalLiveLocation();
  const copy = incidentCopy(lang);
  const [shareState, setShareState] = useState<"idle" | "copied" | "shared">("idle");
  const [sosOpen, setSosOpen] = useState(false);
  const [emergencyCoords, setEmergencyCoords] = useState<EmergencyTarget | null>(null);
  const [manualGpsFix, setManualGpsFix] = useState<GpsFix | null>(null);
  const [gpsBusy, setGpsBusy] = useState(false);
  const [gpsError, setGpsError] = useState<GeolocationErrorInfo | null>(null);
  const [liveConsent, setLiveConsent] = useState(false);
  const [liveDurationMinutes, setLiveDurationMinutes] = useState(120);
  const [selectedSimRoute, setSelectedSimRoute] = useState<BoatRouteId>("veraval");
  const [nowMs, setNowMs] = useState(() => Date.now());
  const mountedRef = useRef(true);

  const isSimulating = Boolean(live?.isSimulating);
  const gpsFix = (live?.isLiveSharing && live.liveFix) ? live.liveFix : manualGpsFix;

  useEffect(() => {
    mountedRef.current = true;
    const timer = window.setInterval(() => setNowMs(Date.now()), 30_000);
    return () => {
      mountedRef.current = false;
      window.clearInterval(timer);
    };
  }, []);

  const fixQuality = useMemo(
    () => (gpsFix ? evaluateFixQuality(gpsFix, nowMs) : null),
    [gpsFix, nowMs],
  );

  const sharePayload = useMemo(
    () =>
      buildLocationSharePayload({
        gpsFix,
        selectedLocation: location,
        locale: lang,
      }),
    [gpsFix, location, lang],
  );

  async function acquireGpsFix(timeoutMs = 15000): Promise<GpsFix | null> {
    if (gpsBusy) return gpsFix;
    setGpsBusy(true);
    setGpsError(null);
    try {
      const fix = await requestHighAccuracyGpsFix(timeoutMs);
      if (!mountedRef.current) return null;
      setManualGpsFix(fix);
      setNowMs(Date.now());
      return fix;
    } catch (err) {
      if (!mountedRef.current) return null;
      const info =
        err && typeof err === "object" && "kind" in err && "message" in err
          ? (err as GeolocationErrorInfo)
          : mapGeolocationError(null);
      setGpsError(info);
      return null;
    } finally {
      if (mountedRef.current) setGpsBusy(false);
    }
  }

  async function openEmergency() {
    if (isSimulating) return;
    let activeFix = gpsFix;
    if (!activeFix && typeof navigator !== "undefined" && navigator.geolocation) {
      activeFix = await acquireGpsFix(6000);
    }
    if (!mountedRef.current) return;

    if (activeFix) {
      setEmergencyCoords({
        lat: activeFix.lat,
        lon: activeFix.lon,
        name: location?.label,
        source: "gps",
        accuracyM: activeFix.accuracyM,
        locationTimestamp: new Date(activeFix.timestamp).toISOString(),
      });
      setSosOpen(true);
      return;
    }

    if (location) {
      setEmergencyCoords({
        lat: location.coords.lat,
        lon: location.coords.lon,
        name: location.label,
        source: "selected",
        accuracyM: null,
        locationTimestamp: new Date().toISOString(),
      });
      setSosOpen(true);
    }
  }

  async function openGpsEmergency() {
    if (isSimulating) return;
    const fix = await acquireGpsFix(10000);
    if (!mountedRef.current || !fix) return;
    setEmergencyCoords({
      lat: fix.lat,
      lon: fix.lon,
      name: location?.label,
      source: "gps",
      accuracyM: fix.accuracyM,
      locationTimestamp: new Date(fix.timestamp).toISOString(),
    });
    setSosOpen(true);
  }

  async function copyShareText(explicitText?: string) {
    const text = explicitText ?? sharePayload?.text;
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      if (mountedRef.current) {
        setShareState("copied");
        window.setTimeout(() => {
          if (mountedRef.current) setShareState("idle");
        }, 3000);
      }
    } catch {
      if (mountedRef.current) setShareState("idle");
    }
  }

  async function shareLocation() {
    let activeFix = gpsFix;
    if (!activeFix && typeof navigator !== "undefined" && navigator.geolocation) {
      activeFix = await acquireGpsFix(10000);
    }
    if (!mountedRef.current) return;

    const payload = buildLocationSharePayload({
      gpsFix: activeFix,
      selectedLocation: location,
      locale: lang,
    });
    if (!payload) return;

    try {
      if (navigator.share) {
        await navigator.share({
          title: "Matsya GPS Location",
          text: payload.text,
          url: payload.mapsUrl,
        });
        if (mountedRef.current) setShareState("shared");
      } else {
        await copyShareText(payload.text);
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      await copyShareText(payload.text);
    }
  }

  const services = getEmergencyServices(lang);
  const accuracyText = formatAccuracyMeters(gpsFix?.accuracyM);
  const speedText = formatSpeedReadout(gpsFix?.speedMps);
  const headingText = formatHeadingReadout(gpsFix?.headingDeg);

  return (
    <AppShell>
      <SEO
        title="Maritime Emergency SOS & Coastal Services | Matsya"
        description="24x7 Marine distress SOS beacon logging, high-accuracy GPS location sharing, Coast Guard MRCC helpline directory, and state fisheries welfare services."
      />
      <h1 className="text-xl font-semibold text-foreground">{t("svc.title")}</h1>

      {/* Emergency SOS & Direct Rescue Card */}
      <div className="mt-4 rounded-md border border-danger/40 bg-danger-surface p-4 shadow-sm">
        <p className="text-sm font-bold text-danger">{t("svc.sos")}</p>
        <p className="mt-1 text-sm font-medium text-foreground/90">{t("svc.sosConfirm")}</p>
        <p className="mt-1 text-xs text-muted-foreground">
          Matsya does not dispatch rescue services. In a life-threatening emergency, call{" "}
          <a href="tel:112" className="font-semibold underline">
            112
          </a>{" "}
          or Indian Coast Guard{" "}
          <a href="tel:1554" className="font-semibold underline">
            1554
          </a>{" "}
          directly.
        </p>

        <div className="mt-3 flex flex-col gap-2 sm:flex-row">
          <a
            href="tel:112"
            className="flex min-h-12 flex-1 items-center justify-center gap-2 rounded-md bg-destructive text-sm font-bold text-white transition hover:brightness-110 shadow-sm"
          >
            <PhoneCall className="size-4" aria-hidden />
            <span>112</span>
          </a>
          <a
            href="tel:1554"
            className="flex min-h-12 flex-1 items-center justify-center gap-2 rounded-md border border-destructive/40 bg-card text-sm font-bold text-destructive transition hover:bg-muted shadow-sm"
          >
            <PhoneCall className="size-4" aria-hidden />
            <span>1554 (Coast Guard)</span>
          </a>
          <button
            type="button"
            className="flex min-h-12 flex-1 cursor-pointer items-center justify-center gap-2 rounded-md bg-danger px-4 text-sm font-bold text-white transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50 shadow-sm"
            onClick={() => void openEmergency()}
            disabled={gpsBusy || isSimulating}
          >
            <Radio className="size-4" aria-hidden />
            <span>
              {isSimulating
                ? "SOS disabled in simulation"
                : gpsBusy
                  ? t("loc.searching")
                  : t("svc.transmitSos")}
            </span>
          </button>
        </div>
        {isSimulating && (
          <div
            role="alert"
            className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-500/50 bg-amber-500/15 p-2.5 text-xs font-medium text-amber-950 dark:text-amber-100"
          >
            <span>
              <strong>Simulation, not live:</strong> SOS recording is disabled while Simulation mode
              is active. Stop simulation to record a real SOS, or dial 112 / 1554 directly.
            </span>
            <button
              type="button"
              onClick={() => live?.stopSimulation()}
              className="min-h-8 shrink-0 cursor-pointer rounded border border-amber-600/50 bg-background px-2.5 text-xs font-bold text-amber-900 hover:bg-muted dark:text-amber-200"
            >
              Stop simulation
            </button>
          </div>
        )}
      </div>

      {/* High-Accuracy GPS & Share My Location Card (C1) */}
      <section
        aria-label="Share my location"
        className="mt-4 rounded-md border border-border bg-card p-4 text-card-foreground shadow-xs"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="flex items-center gap-2 text-base font-semibold text-foreground">
              <Crosshair className="size-4 text-teal-500" aria-hidden />
              <span>{t("svc.shareLocation")}</span>
            </h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              Uses high-accuracy device GPS when available instead of your selected city centre.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void acquireGpsFix(15000)}
            disabled={gpsBusy}
            className="inline-flex min-h-10 shrink-0 cursor-pointer items-center gap-2 rounded-md border border-teal-500/40 bg-teal-500/10 px-3 text-xs font-semibold text-teal-600 transition hover:bg-teal-500/20 disabled:opacity-50 dark:text-teal-300"
          >
            <RefreshCw className={`size-3.5 ${gpsBusy ? "animate-spin" : ""}`} aria-hidden />
            <span>{gpsBusy ? t("loc.searching") : gpsFix ? "Refresh GPS" : "Get GPS fix"}</span>
          </button>
        </div>

        {/* Selected place shown separately from device GPS fix */}
        {location && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-muted/40 px-3 py-2 text-xs">
            <div className="flex min-w-0 items-center gap-2">
              <MapPin className="size-3.5 shrink-0 text-muted-foreground" aria-hidden />
              <span className="font-medium text-muted-foreground">Selected place:</span>
              <span className="truncate font-semibold text-foreground">
                {location.label || formatPreciseCoords(location.coords.lat, location.coords.lon)}
              </span>
            </div>
            <span className="font-mono text-[11px] text-muted-foreground">
              {formatPreciseCoords(location.coords.lat, location.coords.lon)}
            </span>
          </div>
        )}

        {/* Live high-accuracy GPS telemetry readout */}
        {gpsFix ? (
          <div className="mt-3 space-y-2 rounded-md border border-teal-500/30 bg-teal-500/5 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-teal-700 dark:text-teal-300">
                <span className="size-2 rounded-full bg-teal-500" aria-hidden />
                {copy.gps}
              </span>
              <span className="text-xs text-muted-foreground">
                {formatFixTimestamp(gpsFix.timestamp, lang)}
                {fixQuality ? ` · ${formatFixAge(fixQuality.ageSeconds)}` : ""}
              </span>
            </div>

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <div className="rounded border border-border/70 bg-background/80 px-3 py-2">
                <p className="text-[11px] font-medium text-muted-foreground">
                  Coordinates (6 decimals)
                </p>
                <p className="mt-0.5 font-mono text-sm font-semibold text-foreground">
                  {formatPreciseCoords(gpsFix.lat, gpsFix.lon)}
                </p>
              </div>
              <div className="rounded border border-border/70 bg-background/80 px-3 py-2">
                <p className="text-[11px] font-medium text-muted-foreground">Accuracy radius</p>
                <p className="mt-0.5 text-sm font-semibold text-foreground">
                  {accuracyText ?? "Unavailable"}
                </p>
              </div>
              {speedText && (
                <div className="rounded border border-border/70 bg-background/80 px-3 py-2">
                  <p className="flex items-center gap-1 text-[11px] font-medium text-muted-foreground">
                    <Gauge className="size-3" aria-hidden />
                    <span>Speed</span>
                  </p>
                  <p className="mt-0.5 text-sm font-semibold text-foreground">{speedText}</p>
                </div>
              )}
              {headingText && (
                <div className="rounded border border-border/70 bg-background/80 px-3 py-2">
                  <p className="flex items-center gap-1 text-[11px] font-medium text-muted-foreground">
                    <Compass className="size-3" aria-hidden />
                    <span>Heading</span>
                  </p>
                  <p className="mt-0.5 text-sm font-semibold text-foreground">{headingText}</p>
                </div>
              )}
            </div>

            {fixQuality && fixQuality.warnings.length > 0 && (
              <div
                role="status"
                className="space-y-1 rounded-md border border-amber-500/40 bg-amber-500/10 p-2.5 text-xs text-amber-900 dark:text-amber-200"
              >
                {fixQuality.warnings.map((warning) => (
                  <p key={warning} className="flex items-start gap-2">
                    <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-amber-600 dark:text-amber-400" aria-hidden />
                    <span>{warning}</span>
                  </p>
                ))}
              </div>
            )}
          </div>
        ) : (
          <p className="mt-3 text-xs text-muted-foreground">
            Tap <strong>Get GPS fix</strong> to lock your exact coordinates with accuracy in metres,
            speed, heading, and timestamp.
          </p>
        )}

        {/* Clear GPS error handling (permission denied / unavailable / timeout) */}
        {gpsError && (
          <div
            role="alert"
            className="mt-3 flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive"
          >
            <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
            <div className="min-w-0 space-y-1">
              <p className="font-semibold">{gpsError.message}</p>
              <p className="text-foreground/80">
                {location
                  ? `You can still share your selected place (${location.label || formatPreciseCoords(location.coords.lat, location.coords.lon)}) or call 112 / 1554.`
                  : "You can still call 112 or 1554 directly."}
              </p>
            </div>
          </div>
        )}

        {/* Share & Copy action bar */}
        <div className="mt-3 flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => void shareLocation()}
            disabled={!sharePayload && (typeof navigator === "undefined" || !navigator.geolocation)}
            className="inline-flex min-h-11 flex-1 cursor-pointer items-center justify-center gap-2 rounded-md bg-secondary px-3 text-xs font-semibold text-secondary-foreground transition hover:brightness-110 disabled:opacity-50 sm:flex-none"
          >
            <Share2 className="size-4" aria-hidden />
            <span>{t("svc.shareLocation")}</span>
          </button>

          <button
            type="button"
            onClick={() => void copyShareText()}
            disabled={!sharePayload}
            className="inline-flex min-h-11 cursor-pointer items-center justify-center gap-1.5 rounded-md border border-border bg-background px-3 text-xs font-semibold text-foreground transition hover:bg-muted disabled:opacity-50"
          >
            {shareState === "copied" ? (
              <Check className="size-3.5 text-emerald-500" aria-hidden />
            ) : (
              <Copy className="size-3.5" aria-hidden />
            )}
            <span>{shareState === "copied" ? t("svc.copied") : "Copy location"}</span>
          </button>

          {sharePayload && (
            <>
              <a
                href={sharePayload.mapsUrl}
                target="_blank"
                rel="noreferrer"
                className="inline-flex min-h-11 items-center justify-center gap-1.5 rounded-md border border-border bg-background px-3 text-xs font-semibold text-foreground transition hover:bg-muted"
              >
                <ExternalLink className="size-3.5" aria-hidden />
                <span>Google Maps</span>
              </a>
              <a
                href={sharePayload.whatsappUrl}
                target="_blank"
                rel="noreferrer"
                className="inline-flex min-h-11 items-center justify-center gap-1.5 rounded-md border border-emerald-500/40 bg-emerald-500/10 px-3 text-xs font-semibold text-emerald-700 transition hover:bg-emerald-500/20 dark:text-emerald-300"
              >
                <MessageCircle className="size-3.5" aria-hidden />
                <span>WhatsApp</span>
              </a>
              <a
                href={sharePayload.smsUrl}
                className="inline-flex min-h-11 items-center justify-center gap-1.5 rounded-md border border-border bg-background px-3 text-xs font-semibold text-foreground transition hover:bg-muted"
              >
                <MessageSquare className="size-3.5" aria-hidden />
                <span>SMS</span>
              </a>
            </>
          )}
        </div>

        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted-foreground">
          <span>
            {sharePayload?.target.source === "gps"
              ? `Ready to share device GPS fix (${formatPreciseCoords(sharePayload.target.lat, sharePayload.target.lon)}).`
              : location
                ? "No GPS fix yet — tapping Share will request device GPS first, or fall back to your selected place."
                : "Tap Get GPS fix to share your coordinates."}
          </span>
          {location && !gpsFix && (
            <button
              type="button"
              className="underline hover:text-foreground"
              disabled={gpsBusy}
              onClick={() => void openGpsEmergency()}
            >
              {copy.useGps}
            </button>
          )}
        </div>

        {shareState === "shared" && (
          <p className="mt-2 text-xs text-emerald-600 dark:text-emerald-400" role="status">
            Location shared.
          </p>
        )}
      </section>

      {/* Explicit-Consent Live Sharing Mode Card (C2) */}
      {live && (
        <section
          aria-label="Live location sharing"
          className="mt-4 rounded-md border border-border bg-card p-4 text-card-foreground shadow-xs"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <h2 className="flex items-center gap-2 text-base font-semibold text-foreground">
                <Navigation className="size-4 text-emerald-500" aria-hidden />
                <span>Live location sharing</span>
              </h2>
              <p className="mt-0.5 text-xs text-muted-foreground">
                Continuously records your GPS track with automatic expiry while this screen stays open.
              </p>
            </div>
            {live.isLiveSharing && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
                <span className="size-2 animate-pulse rounded-full bg-emerald-500" aria-hidden />
                Active
              </span>
            )}
          </div>

          {live.isLiveSharing ? (
            <div className="mt-3 space-y-3 rounded-md border border-emerald-500/40 bg-emerald-500/10 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="text-sm font-bold text-emerald-900 dark:text-emerald-100">
                    Sharing live until you stop
                  </p>
                  <p className="mt-0.5 text-xs text-emerald-800/90 dark:text-emerald-200/90">
                    {live.livePointCount} point{live.livePointCount === 1 ? "" : "s"} recorded
                    {live.liveExpiresAt
                      ? ` · Auto-expires at ${new Date(live.liveExpiresAt).toLocaleTimeString(lang)}`
                      : ""}
                    {live.lastSyncedAt
                      ? ` · Last synced ${new Date(live.lastSyncedAt).toLocaleTimeString(lang)}`
                      : ""}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void live.stopLiveSharing()}
                  className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-md bg-destructive px-3 text-xs font-bold text-white transition hover:brightness-110"
                >
                  <Square className="size-3.5 fill-current" aria-hidden />
                  <span>Stop sharing</span>
                </button>
              </div>
            </div>
          ) : (
            <div className="mt-3 space-y-3">
              <label className="flex cursor-pointer items-start gap-2.5 text-xs text-foreground">
                <input
                  type="checkbox"
                  checked={liveConsent}
                  onChange={(e) => setLiveConsent(e.target.checked)}
                  className="mt-0.5 size-4 shrink-0 rounded border-border accent-emerald-600"
                />
                <span>
                  I explicitly consent to share my live GPS track with Matsya until I stop sharing or
                  the expiry window ends.
                </span>
              </label>

              <div className="flex flex-wrap items-center gap-2">
                <label className="flex items-center gap-2 text-xs text-muted-foreground">
                  <span>Auto-expire after:</span>
                  <select
                    value={liveDurationMinutes}
                    onChange={(e) => setLiveDurationMinutes(Number(e.target.value))}
                    disabled={live.isStartingLive}
                    className="min-h-10 rounded-md border border-input bg-background px-2.5 text-xs text-foreground"
                  >
                    <option value={30}>30 minutes</option>
                    <option value={60}>1 hour</option>
                    <option value={120}>2 hours</option>
                    <option value={240}>4 hours</option>
                  </select>
                </label>

                <button
                  type="button"
                  disabled={!liveConsent || live.isStartingLive}
                  onClick={() =>
                    void live.startLiveSharing({
                      consentConfirmed: liveConsent,
                      durationMinutes: liveDurationMinutes,
                    })
                  }
                  className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-md bg-emerald-600 px-4 text-xs font-bold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <Navigation className="size-3.5" aria-hidden />
                  <span>{live.isStartingLive ? t("loc.searching") : "Start live sharing"}</span>
                </button>
              </div>
            </div>
          )}

          {live.liveError && (
            <p role="alert" className="mt-3 rounded-md border border-destructive/40 bg-destructive/10 p-2.5 text-xs text-destructive">
              {live.liveError}
            </p>
          )}

          <div className="mt-3 flex items-start gap-2 rounded-md border border-border bg-muted/40 p-2.5 text-xs text-muted-foreground">
            <Info className="mt-0.5 size-4 shrink-0 text-teal-500" aria-hidden />
            <p>
              <strong>Web browser limit:</strong> A website cannot track your phone when the screen is
              locked or the browser is closed (especially on iPhone). Keep Matsya open and your screen
              awake during live sharing; continuous background tracking at sea requires a native app.
            </p>
          </div>
        </section>
      )}

      {/* Demo Boat Track Simulation Card (C3 — demo accounts / DEMO_MODE only) */}
      {live?.canUseSimulation && (
        <section
          aria-label="Boat track simulation"
          className="mt-4 rounded-md border border-amber-500/40 bg-card p-4 text-card-foreground shadow-xs"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <h2 className="flex items-center gap-2 text-base font-semibold text-foreground">
                <Ship className="size-4 text-amber-500" aria-hidden />
                <span>Coastal boat track simulation</span>
              </h2>
              <p className="mt-0.5 text-xs text-muted-foreground">
                Demo-only coastal vessel replay with moving marker and realistic GPS accuracy. Cannot
                be used to record real SOS alerts.
              </p>
            </div>
            <span className="rounded-full border border-amber-500/50 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-bold text-amber-900 dark:text-amber-200">
              Simulation, not live
            </span>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-2 text-xs text-muted-foreground">
              <span>Demo route:</span>
              <select
                value={live.isSimulating ? live.simulationRouteId : selectedSimRoute}
                onChange={(e) => {
                  const next = e.target.value as BoatRouteId;
                  setSelectedSimRoute(next);
                  if (live.isSimulating) live.startSimulation(next);
                }}
                className="min-h-10 rounded-md border border-input bg-background px-2.5 text-xs text-foreground"
              >
                {Object.values(BOAT_SIMULATION_ROUTES).map((route) => (
                  <option key={route.id} value={route.id}>
                    {route.name}
                  </option>
                ))}
              </select>
            </label>

            {live.isSimulating ? (
              <button
                type="button"
                onClick={() => live.stopSimulation()}
                className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-md bg-amber-600 px-4 text-xs font-bold text-white transition hover:bg-amber-700"
              >
                <Square className="size-3.5 fill-current" aria-hidden />
                <span>Stop simulation</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={() => live.startSimulation(selectedSimRoute)}
                className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-md border border-amber-500/50 bg-amber-500/15 px-4 text-xs font-bold text-amber-900 transition hover:bg-amber-500/25 dark:text-amber-200"
              >
                <Play className="size-3.5 fill-current" aria-hidden />
                <span>Start boat simulation</span>
              </button>
            )}

            {live.isSimulating && (
              <Link
                to="/map"
                className="inline-flex min-h-10 items-center gap-1.5 rounded-md border border-border bg-background px-3 text-xs font-semibold text-foreground transition hover:bg-muted"
              >
                <MapIcon className="size-3.5 text-amber-500" aria-hidden />
                <span>View moving boat on map</span>
              </Link>
            )}
          </div>

          {live.isSimulating && live.simulationFix && (
            <div className="mt-3 grid grid-cols-1 gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 p-3 text-xs sm:grid-cols-3">
              <div>
                <p className="text-[11px] text-muted-foreground">Simulated position</p>
                <p className="font-mono font-semibold text-foreground">
                  {formatPreciseCoords(live.simulationFix.lat, live.simulationFix.lon)}
                </p>
              </div>
              <div>
                <p className="text-[11px] text-muted-foreground">Simulated accuracy</p>
                <p className="font-semibold text-foreground">
                  {formatAccuracyMeters(live.simulationFix.accuracyM) ?? "±10 m"}
                </p>
              </div>
              <div>
                <p className="text-[11px] text-muted-foreground">Speed & heading</p>
                <p className="font-semibold text-foreground">
                  {formatSpeedReadout(live.simulationFix.speedMps) ?? "—"} ·{" "}
                  {formatHeadingReadout(live.simulationFix.headingDeg) ?? "—"}
                </p>
              </div>
            </div>
          )}
        </section>
      )}

      {emergencyCoords && sosOpen && (
        <EmergencySOSModal
          isOpen={sosOpen}
          onClose={() => setSosOpen(false)}
          userLocation={emergencyCoords}
          currentLang={lang}
          locationName={emergencyCoords.name}
          locationSource={emergencyCoords.source}
          accuracyM={emergencyCoords.accuracyM}
          locationTimestamp={emergencyCoords.locationTimestamp}
          reporterName={user?.name}
          reporterPhone={user?.mobileNumber}
          reporterPhoneVerified={user?.phoneVerified}
          isSimulating={isSimulating}
        />
      )}

      <ul className="mt-4 space-y-3">
        {services.map((s) => (
          <li key={s.id} className="rounded-md border border-border bg-card p-4 text-card-foreground shadow-xs">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <h2 className="text-sm font-semibold text-foreground">{s.name}</h2>
                <p className="mt-1 text-sm text-muted-foreground">{s.description}</p>
                <p className="mt-2 text-xs text-muted-foreground">
                  {t("state.source")}: {s.source}
                </p>
              </div>
              <a
                href={`tel:${s.phone}`}
                className="flex min-h-11 shrink-0 items-center gap-2 rounded-md bg-secondary px-4 text-sm font-semibold text-secondary-foreground transition hover:brightness-110 shadow-xs"
              >
                <PhoneCall className="size-4" aria-hidden />
                <span>{t("svc.call")}</span>
              </a>
            </div>
          </li>
        ))}
      </ul>
    </AppShell>
  );
}
