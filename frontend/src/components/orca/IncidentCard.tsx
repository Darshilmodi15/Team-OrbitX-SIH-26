import { useState } from "react";
import { useI18n } from "@/lib/orca/i18n";
import { incidentCopy } from "@/lib/orca/incident-copy";
import {
  buildGoogleMapsUrl,
  formatAccuracyMeters,
  formatPreciseCoords,
  LOW_ACCURACY_THRESHOLD_M,
} from "@/lib/orca/location-share";

type Incident = {
  sos_id: string;
  status: string;
  broadcast_timestamp?: string;
  assigned_mrcc?: string;
  mayday_message?: string;
  recorded_telemetry?: {
    lat?: number;
    lon?: number;
    accuracy_m?: number | null;
    location_timestamp?: string | null;
    location_name?: string;
    location_source?: string;
    reporter_name?: string | null;
    notes?: string;
    emergency_nature?: string;
    vessel_name?: string;
    contact_phone?: string;
    contact_phone_verified?: boolean;
  };
};

type Props = {
  incident: Incident;
  onStatusChange?: (sosId: string, nextStatus: "RESPONDING" | "RESOLVED") => Promise<void> | void;
  updating?: boolean;
};

export function IncidentCard({ incident: s, onStatusChange, updating = false }: Props) {
  const { lang, t } = useI18n();
  const copy = incidentCopy(lang);
  const data = s.recorded_telemetry;
  const source = data?.location_source;
  const [copied, setCopied] = useState(false);

  const badgeClass =
    s.status === "RESOLVED"
      ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-500"
      : s.status === "RESPONDING"
        ? "border-amber-500/40 bg-amber-500/10 text-amber-500"
        : "border-rose-500/40 bg-rose-500/10 text-rose-500";

  const hasCoords =
    typeof data?.lat === "number" &&
    Number.isFinite(data.lat) &&
    typeof data?.lon === "number" &&
    Number.isFinite(data.lon);
  const preciseCoords = hasCoords ? formatPreciseCoords(data!.lat!, data!.lon!) : "—";
  const mapsUrl = hasCoords ? buildGoogleMapsUrl(data!.lat!, data!.lon!) : null;
  const accuracyText = formatAccuracyMeters(data?.accuracy_m);
  const isLowAccuracy =
    typeof data?.accuracy_m === "number" &&
    Number.isFinite(data.accuracy_m) &&
    data.accuracy_m > LOW_ACCURACY_THRESHOLD_M;
  const fixTimestamp = data?.location_timestamp || s.broadcast_timestamp;

  function copyMayday() {
    if (!s.mayday_message || !navigator.clipboard?.writeText) return;
    void navigator.clipboard
      .writeText(s.mayday_message)
      .then(() => {
        setCopied(true);
        window.setTimeout(() => setCopied(false), 2000);
      })
      .catch(() => {});
  }

  return (
    <article className="space-y-3 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <strong>{s.sos_id}</strong>
          <span className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${badgeClass}`}>
            {t(
              s.status === "RECEIVED"
                ? "sos.status.RECEIVED"
                : s.status === "RESOLVED"
                  ? "sos.status.RESOLVED"
                  : s.status === "RESPONDING"
                    ? "sos.status.IN_PROGRESS"
                    : "chat.unavailable",
            )}
          </span>
        </div>
        <time className="text-xs text-muted-foreground">
          Received: {s.broadcast_timestamp ? new Date(s.broadcast_timestamp).toLocaleString(lang) : "—"}
        </time>
      </div>

      {/* Precise GPS / Incident Location Block */}
      <div className="space-y-1 rounded-md border border-border/80 bg-muted/30 p-3">
        <p className="text-xs font-medium text-muted-foreground">{copy.incident}</p>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="font-mono text-base font-semibold text-foreground">{preciseCoords}</p>
          {mapsUrl && (
            <a
              href={mapsUrl}
              target="_blank"
              rel="noreferrer"
              className="text-xs font-semibold text-teal-600 underline hover:text-teal-500 dark:text-teal-400"
            >
              Open in Google Maps
            </a>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span>
            Source:{" "}
            <strong className="text-foreground">
              {source === "selected" || source === "gps" || source === "manual"
                ? copy[source]
                : copy.unspecified}
            </strong>
          </span>
          <span>·</span>
          <span>
            Accuracy:{" "}
            <strong className="text-foreground">{accuracyText ?? "Not reported"}</strong>
          </span>
          {isLowAccuracy && (
            <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[10px] font-semibold text-amber-800 dark:text-amber-300">
              Low accuracy
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
          <span>
            Selected place:{" "}
            <strong className="text-foreground">
              {data?.location_name || t("chat.unavailable")}
            </strong>
          </span>
          <span>
            Location timestamp:{" "}
            <strong className="text-foreground">
              {fixTimestamp ? new Date(fixTimestamp).toLocaleString(lang) : "—"}
            </strong>
          </span>
        </div>
      </div>

      {/* Reporter Identity & Contact Details */}
      <div className="space-y-1 text-sm">
        <p>
          <span className="text-muted-foreground">Reporter: </span>
          <strong>{data?.reporter_name || data?.vessel_name || t("chat.unavailable")}</strong>
        </p>
        {data?.vessel_name && data?.reporter_name && data.vessel_name !== data.reporter_name && (
          <p className="text-xs text-muted-foreground">Vessel: {data.vessel_name}</p>
        )}
        <p className="flex flex-wrap items-center gap-1.5">
          <span className="text-muted-foreground">{t("ops.contact")}: </span>
          {data?.contact_phone ? (
            <>
              <a
                href={`tel:${data.contact_phone}`}
                className="font-mono font-semibold underline hover:text-teal-500"
              >
                {data.contact_phone}
              </a>
              {data.contact_phone_verified !== true && (
                <span className="rounded-full border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-amber-700 dark:text-amber-300">
                  Not verified
                </span>
              )}
            </>
          ) : (
            <span>{t("chat.unavailable")}</span>
          )}
        </p>
      </div>

      <p className="text-sm">
        <span className="text-muted-foreground">{copy.nature}: </span>
        {data?.emergency_nature || t("chat.unavailable")}
      </p>
      <p className="whitespace-pre-wrap break-words text-sm">{data?.notes || copy.noDescription}</p>

      <div className="space-y-1 border-t pt-2 text-xs text-muted-foreground">
        <p>
          {copy.contact}: {s.assigned_mrcc || t("chat.unavailable")}
        </p>
        <p className="font-medium text-foreground/80">
          {copy.noDispatch} Matsya does not dispatch rescue services — coordinate directly with 112
          or Indian Coast Guard 1554.
        </p>
      </div>

      {onStatusChange && s.status !== "RESOLVED" && (
        <div className="flex flex-wrap gap-2 pt-1">
          {s.status === "RECEIVED" && (
            <button
              type="button"
              disabled={updating}
              onClick={() => void onStatusChange(s.sos_id, "RESPONDING")}
              className="min-h-10 cursor-pointer rounded-md border border-amber-500/50 bg-amber-500/10 px-3 text-xs font-semibold text-amber-500 transition hover:bg-amber-500/20 disabled:opacity-50"
            >
              Mark Responding
            </button>
          )}
          <button
            type="button"
            disabled={updating}
            onClick={() => void onStatusChange(s.sos_id, "RESOLVED")}
            className="min-h-10 cursor-pointer rounded-md border border-emerald-500/50 bg-emerald-500/10 px-3 text-xs font-semibold text-emerald-500 transition hover:bg-emerald-500/20 disabled:opacity-50"
          >
            Mark Resolved
          </button>
        </div>
      )}

      {s.mayday_message && (
        <details>
          <summary className="min-h-11 cursor-pointer py-3 text-sm">{copy.transcript}</summary>
          <div className="space-y-2">
            <pre className="max-w-full overflow-x-auto whitespace-pre-wrap break-words rounded-md border border-border bg-muted/40 p-3 text-xs">
              {s.mayday_message}
            </pre>
            <button
              type="button"
              onClick={copyMayday}
              className="min-h-9 cursor-pointer rounded border border-border px-3 text-xs font-medium hover:bg-muted"
            >
              {copied ? "Copied MAYDAY" : "Copy MAYDAY"}
            </button>
          </div>
        </details>
      )}
    </article>
  );
}
