import { useEffect, useState } from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";

import { useI18n } from "@/lib/orca/i18n";
import { statusBannerCopy } from "@/lib/orca/status-banner-copy";
import {
  checkBackendHealth,
  getLastBackendHealth,
  subscribeBackendHealth,
  type BackendHealthStatus,
} from "@/services/api";

export function ServiceStatusBanner() {
  const { lang } = useI18n();
  const copy = statusBannerCopy[lang] ?? statusBannerCopy.en;
  const [health, setHealth] = useState<BackendHealthStatus | null>(() => {
    try {
      return typeof getLastBackendHealth === "function" ? getLastBackendHealth() : null;
    } catch {
      return null;
    }
  });
  const [checking, setChecking] = useState(false);

  useEffect(() => {
    try {
      if (typeof subscribeBackendHealth !== "function") return;
      return subscribeBackendHealth((next) => setHealth(next));
    } catch {
      return;
    }
  }, []);

  if (!health || (health.ok && health.loginAvailable)) {
    return null;
  }

  const handleRetry = async () => {
    if (checking) return;
    setChecking(true);
    try {
      if (typeof checkBackendHealth === "function") {
        const next = await checkBackendHealth(10_000);
        setHealth(next);
      }
    } finally {
      setChecking(false);
    }
  };

  return (
    <div
      role="alert"
      data-testid="service-status-banner"
      className="mt-4 flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-amber-500/50 bg-amber-500/15 px-3.5 py-3 text-xs text-amber-950 dark:text-amber-100"
    >
      <div className="flex min-w-0 flex-1 items-start gap-2">
        <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-700 dark:text-amber-300" aria-hidden />
        <p className="font-semibold leading-relaxed">{copy.loginUnavailable}</p>
      </div>
      <button
        type="button"
        onClick={() => void handleRetry()}
        disabled={checking}
        className="inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-md border border-amber-600/50 bg-background px-2.5 py-1.5 text-[11px] font-bold text-amber-900 transition hover:bg-muted disabled:opacity-60 dark:text-amber-200"
      >
        <RefreshCw className={`size-3 ${checking ? "animate-spin" : ""}`} aria-hidden />
        <span>{checking ? copy.checking : copy.checkAgain}</span>
      </button>
    </div>
  );
}
