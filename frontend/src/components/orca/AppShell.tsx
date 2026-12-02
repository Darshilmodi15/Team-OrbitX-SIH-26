import { Link, useLocation } from "react-router-dom";
import {
  Bell,
  HelpCircle,
  LayoutDashboard,
  LifeBuoy,
  Map as MapIcon,
  MessageSquare,
  MessageSquarePlus,
  Settings,
} from "lucide-react";
import { useState, type ReactNode } from "react";

import { MatsyaWordmark } from "./Logo";
import { LanguageMenu } from "./LanguageMenu";
import { ThemeToggle } from "./ThemeToggle";
import { AppearanceMenu } from "./AppearanceMenu";
import { NotificationBell } from "./NotificationBell";
import { GuidedTour } from "./GuidedTour";
import { Footer } from "@/components/Footer";
import { useI18n } from "@/lib/orca/i18n";
import { faqCopy } from "@/lib/orca/faq-copy";
import { feedbackCopy, openFeedbackModal } from "@/lib/orca/feedback-copy";
import { useOptionalLiveLocation } from "@/lib/orca/live-location";
import { formatAccuracyMeters, formatPreciseCoords } from "@/lib/orca/location-share";
import { useSession } from "@/lib/orca/session";
import { cn } from "@/lib/utils";

const NAV = [
  { to: "/dashboard", key: "nav.dashboard" as const, Icon: LayoutDashboard, tourId: "nav-dashboard" },
  { to: "/map", key: "nav.map" as const, Icon: MapIcon, tourId: "nav-map" },
  { to: "/assistant", key: "nav.assistant" as const, Icon: MessageSquare, tourId: "nav-assistant" },
  { to: "/alerts", key: "nav.alerts" as const, Icon: Bell, tourId: "nav-alerts" },
  { to: "/services", key: "nav.services" as const, Icon: LifeBuoy, tourId: "nav-services" },
];

export function AppShell({ children }: { children: ReactNode }) {
  const { lang, t } = useI18n();
  const faqLabel = (faqCopy[lang] ?? faqCopy.en).navLabel;
  const feedbackLabel = (feedbackCopy[lang] ?? feedbackCopy.en).buttonLabel;
  const { user, location } = useSession();
  const live = useOptionalLiveLocation();
  const { pathname } = useLocation();
  const [locationNotice, setLocationNotice] = useState(false);
  const checkLocation = (event: React.MouseEvent<HTMLAnchorElement>) => {
    if (pathname === "/location" && location?.area !== "coastal") { event.preventDefault(); setLocationNotice(true); }
  };
  const nav = user?.role === "admin"
    ? [
        { to: "/admin", key: t("ops.system"), Icon: LayoutDashboard, tourId: "nav-dashboard" },
        { to: "/settings", key: t("nav.settings"), Icon: Settings, tourId: "nav-settings" },
      ]
    : user?.role === "government"
      ? [
          { to: "/officer", key: t("ops.overview"), Icon: LayoutDashboard, tourId: "nav-dashboard" },
          { to: "/map", key: t("nav.map"), Icon: MapIcon, tourId: "nav-map" },
          { to: "/alerts", key: t("nav.alerts"), Icon: Bell, tourId: "nav-alerts" },
        ]
      : NAV.map((item) => ({ ...item, key: t(item.key) }));

  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground selection:bg-teal-500/30">
      <a href="#main-content" className="sr-only focus:not-sr-only focus:p-3">{t("cta.continue")}</a>
      <header className="sticky top-0 z-30 border-b border-border bg-card/95 backdrop-blur">
        <div className="orca-container flex h-14 items-center justify-between gap-3">
          <Link to="/dashboard" className="min-w-0 flex-1">
            <MatsyaWordmark compact />
          </Link>

          <nav className="hidden items-center gap-1 lg:flex" aria-label="Primary">
            {nav.map(({ to, key, Icon, tourId }) => {
              const isActive = pathname === to || (to === "/assistant" && pathname.startsWith("/assistant/c/"));
              return (
                <Link
                  key={to}
                  to={to}
                  data-tour={tourId}
                  onClick={checkLocation}
                  aria-current={isActive ? "page" : undefined}
                  className={cn(
                    "inline-flex items-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-all",
                    isActive
                      ? "bg-teal-500/15 text-teal-700 dark:text-teal-400 font-bold border border-teal-500/30 shadow-xs"
                      : "text-muted-foreground hover:bg-muted hover:text-foreground",
                  )}
                >
                  <Icon className={cn("size-4", isActive ? "text-teal-700 dark:text-teal-400" : "text-muted-foreground")} aria-hidden />
                  <span className={isActive ? "text-teal-700 dark:text-teal-400 font-bold" : "text-foreground"}>{key}</span>
                </Link>
              );
            })}
          </nav>

          <div className="flex shrink-0 items-center gap-0.5 sm:gap-1.5">
            {user && user.role !== "user" && <span className="hidden rounded-full border border-teal-500/30 bg-teal-500/10 px-2 py-1 text-[10px] font-semibold uppercase tracking-wide text-teal-700 dark:text-teal-300 sm:inline">
              {t(user?.role === "government" ? "ops.officer" : user?.role === "admin" ? "ops.admin" : "nav.dashboard")}
            </span>}
            <LanguageMenu />
            <ThemeToggle />
            <AppearanceMenu />
            <NotificationBell />
            <Link
              to="/faq"
              data-tour="nav-faq"
              aria-label={faqLabel}
              title={faqLabel}
              aria-current={pathname === "/faq" ? "page" : undefined}
              className={cn(
                "hidden sm:inline-flex size-9 items-center justify-center rounded-md transition-colors",
                pathname === "/faq"
                  ? "bg-teal-500/15 text-teal-600 dark:text-teal-400"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground",
              )}
            >
              <HelpCircle className="size-5" aria-hidden />
            </Link>
            <button
              type="button"
              data-tour="nav-feedback"
              onClick={openFeedbackModal}
              aria-label={feedbackLabel}
              title={feedbackLabel}
              className="inline-flex size-8 sm:size-9 cursor-pointer items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            >
              <MessageSquarePlus className="size-4 sm:size-5" aria-hidden />
            </button>
            <Link
              to="/settings"
              data-tour="nav-settings"
              aria-label={t("nav.settings")}
              className="inline-flex size-8 sm:size-9 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            >
              <Settings className="size-4 sm:size-5" aria-hidden />
            </Link>
          </div>
        </div>
        {location?.label && (
          <div className="border-t border-border bg-surface text-surface-foreground">
            <div className="orca-container flex h-9 items-center justify-between gap-2 text-xs">
              <span className="truncate font-medium text-foreground">{location.label}</span>
              <Link to="/location" className="shrink-0 font-bold text-teal-700 hover:text-teal-800 dark:text-teal-400 dark:hover:text-teal-300 underline-offset-2 hover:underline">
                {t("loc.change")}
              </Link>
            </div>
          </div>
        )}
        {live?.isLiveSharing && (
          <div
            role="status"
            aria-live="polite"
            className="border-t border-emerald-500/40 bg-emerald-500/15 text-emerald-950 dark:text-emerald-100"
          >
            <div className="orca-container flex flex-wrap items-center justify-between gap-2 py-2 text-xs">
              <div className="flex min-w-0 flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1.5 font-bold">
                  <span className="size-2 animate-pulse rounded-full bg-emerald-500" aria-hidden />
                  Sharing live until you stop
                </span>
                {live.liveFix && (
                  <span className="font-mono text-[11px] opacity-90">
                    {formatPreciseCoords(live.liveFix.lat, live.liveFix.lon)}
                    {formatAccuracyMeters(live.liveFix.accuracyM)
                      ? ` (${formatAccuracyMeters(live.liveFix.accuracyM)})`
                      : ""}
                  </span>
                )}
                {live.liveExpiresAt && (
                  <span className="text-[11px] opacity-80">
                    · Expires {new Date(live.liveExpiresAt).toLocaleTimeString(lang)}
                  </span>
                )}
              </div>
              <button
                type="button"
                onClick={() => void live.stopLiveSharing()}
                className="min-h-8 shrink-0 cursor-pointer rounded-md border border-emerald-600/50 bg-background px-2.5 text-xs font-bold text-emerald-800 transition hover:bg-muted dark:text-emerald-200"
              >
                Stop sharing
              </button>
            </div>
          </div>
        )}
        {live?.isSimulating && (
          <div
            role="status"
            aria-live="polite"
            className="border-t border-amber-500/50 bg-amber-500/20 text-amber-950 dark:text-amber-100"
          >
            <div className="orca-container flex flex-wrap items-center justify-between gap-2 py-2 text-xs">
              <div className="flex min-w-0 flex-wrap items-center gap-2">
                <span className="rounded bg-amber-600 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-white">
                  Simulation, not live
                </span>
                <span className="font-semibold">{live.simulationRouteName}</span>
                {live.simulationFix && (
                  <span className="font-mono text-[11px] opacity-90">
                    {formatPreciseCoords(live.simulationFix.lat, live.simulationFix.lon)}
                    {formatAccuracyMeters(live.simulationFix.accuracyM)
                      ? ` (${formatAccuracyMeters(live.simulationFix.accuracyM)})`
                      : ""}
                  </span>
                )}
                <span className="font-semibold text-destructive">· SOS recording disabled</span>
              </div>
              <button
                type="button"
                onClick={() => live.stopSimulation()}
                className="min-h-8 shrink-0 cursor-pointer rounded-md border border-amber-600/50 bg-background px-2.5 text-xs font-bold text-amber-900 transition hover:bg-muted dark:text-amber-200"
              >
                Stop simulation
              </button>
            </div>
          </div>
        )}
      </header>

      <main id="main-content" tabIndex={-1} className="orca-container w-full flex-1 py-4 pb-24 lg:pb-8">{locationNotice && <p role="alert" className="mb-4 rounded-md border border-border bg-muted p-3">{t("loc.title")}. {t("loc.why")}</p>}{children}</main>

      {/* Official Footnote / Contact info on desktop & mobile */}
      <Footer />

      {/* Mobile Bottom Navigation Bar */}
      <nav
        className="fixed inset-x-0 bottom-0 z-30 border-t border-border bg-card/95 backdrop-blur-md lg:hidden"
        aria-label="Primary mobile"
      >
        <ul className="grid" style={{ gridTemplateColumns: `repeat(${nav.length}, minmax(0, 1fr))` }}>
          {nav.slice(0, 5).map(({ to, key, Icon, tourId }) => {
            const isActive = pathname === to || (to === "/assistant" && pathname.startsWith("/assistant/c/"));
            return (
              <li key={to}>
                <Link
                  to={to}
                  data-tour={tourId}
                  onClick={checkLocation}
                  aria-current={isActive ? "page" : undefined}
                  className={cn(
                    "flex min-h-14 flex-col items-center justify-center gap-1 px-1 py-2 text-[11px] font-medium transition-colors",
                    isActive ? "text-teal-700 dark:text-teal-400 font-bold" : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  <Icon className={cn("size-5", isActive ? "text-teal-700 dark:text-teal-400" : "text-muted-foreground")} aria-hidden />
                  <span className={cn("w-full truncate text-center", isActive ? "text-teal-700 dark:text-teal-400 font-bold" : "text-foreground")}>{key}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
      <GuidedTour />
    </div>
  );
}
