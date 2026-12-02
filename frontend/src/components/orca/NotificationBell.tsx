import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  Bell,
  Check,
  CheckCheck,
  Info,
  Loader2,
  ShieldAlert,
} from "lucide-react";

import { useI18n } from "@/lib/orca/i18n";
import { notificationBellCopy } from "@/lib/orca/notification-bell-copy";
import { useSession } from "@/lib/orca/session";
import {
  fetchNotifications,
  markAllNotificationsAsRead,
  markNotificationAsRead,
  type InAppNotification,
} from "@/services/api";
import { cn } from "@/lib/utils";

type FilterKind = "all" | "sos" | "alerts" | "system";

function matchesFilter(item: InAppNotification, filter: FilterKind): boolean {
  if (filter === "all") return true;
  const cat = (item.category || "").toUpperCase();
  if (filter === "sos") return cat === "SOS";
  if (filter === "system") return cat === "SYSTEM";
  return cat !== "SOS" && cat !== "SYSTEM";
}

function formatTimestamp(iso: string, lang: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  try {
    return date.toLocaleString(lang, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return date.toLocaleString("en-IN", {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }
}

export function NotificationBell() {
  const { lang } = useI18n();
  const copy = notificationBellCopy[lang] ?? notificationBellCopy.en;
  const { user } = useSession();
  const navigate = useNavigate();

  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState<FilterKind>("all");
  const [items, setItems] = useState<InAppNotification[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  const [busyAll, setBusyAll] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelId = useId();

  const userId = user?.id ?? null;

  const load = useCallback(async (showSpinner = false) => {
    if (!userId) return;
    let fetcher: typeof fetchNotifications;
    try {
      fetcher = fetchNotifications;
      if (typeof fetcher !== "function") return;
    } catch {
      return;
    }
    if (showSpinner) setLoading(true);
    setError(false);
    try {
      const data = await fetcher();
      const list = Array.isArray(data?.notifications) ? data.notifications : [];
      setItems(list);
      setUnreadCount(
        typeof data?.unread_count === "number"
          ? data.unread_count
          : list.filter((n: InAppNotification) => !n.is_read).length,
      );
    } catch {
      setError(true);
    } finally {
      if (showSpinner) setLoading(false);
    }
  }, [userId]);

  useEffect(() => {
    if (!userId) return;
    let active = true;
    const sync = async () => {
      if (!active) return;
      await load(false);
    };
    void sync();
    const interval = window.setInterval(() => {
      if (!document.hidden && active) void load(false);
    }, 60_000);
    const onRefresh = () => {
      if (active) void load(false);
    };
    window.addEventListener("matsya:notifications-refresh", onRefresh);
    return () => {
      active = false;
      window.clearInterval(interval);
      window.removeEventListener("matsya:notifications-refresh", onRefresh);
    };
  }, [userId, load]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [open]);

  const filtered = useMemo(
    () => items.filter((item) => matchesFilter(item, filter)),
    [items, filter],
  );

  if (!user) return null;

  const handleToggle = () => {
    const next = !open;
    setOpen(next);
    if (next) void load(items.length === 0);
  };

  const handleMarkRead = async (item: InAppNotification) => {
    if (item.is_read || busyId === item.id) return;
    setBusyId(item.id);
    try {
      await markNotificationAsRead(item.id);
      setItems((prev) =>
        prev.map((row) => (row.id === item.id ? { ...row, is_read: true } : row)),
      );
      setUnreadCount((prev) => Math.max(0, prev - 1));
    } catch {
      // keep existing state; user can retry
    } finally {
      setBusyId(null);
    }
  };

  const handleMarkAllRead = async () => {
    if (unreadCount === 0 || busyAll) return;
    setBusyAll(true);
    try {
      await markAllNotificationsAsRead();
      setItems((prev) => prev.map((row) => ({ ...row, is_read: true })));
      setUnreadCount(0);
    } catch {
      // keep existing state
    } finally {
      setBusyAll(false);
    }
  };

  const handleOpenItem = async (item: InAppNotification) => {
    if (!item.is_read) {
      await handleMarkRead(item);
    }
    if (item.action_link && item.action_link.startsWith("/")) {
      setOpen(false);
      navigate(item.action_link);
    }
  };

  const buttonAriaLabel =
    unreadCount > 0 ? copy.buttonWithUnread(unreadCount) : copy.buttonLabel;

  return (
    <div
      ref={containerRef}
      className="relative shrink-0"
      onKeyDown={(event) => {
        if (event.key === "Escape" && open) {
          setOpen(false);
          triggerRef.current?.focus();
        }
      }}
    >
      <button
        ref={triggerRef}
        type="button"
        data-testid="notification-bell-trigger"
        data-tour="nav-notifications"
        aria-label={buttonAriaLabel}
        title={buttonAriaLabel}
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={handleToggle}
        className={cn(
          "relative inline-flex size-8 sm:size-9 cursor-pointer items-center justify-center rounded-md transition-colors",
          open
            ? "bg-teal-500/15 text-teal-600 dark:text-teal-400"
            : "text-muted-foreground hover:bg-muted hover:text-foreground",
        )}
      >
        <Bell className="size-4 sm:size-5" aria-hidden />
        {unreadCount > 0 && (
          <span
            data-testid="notification-bell-badge"
            className="absolute -right-0.5 -top-0.5 inline-flex min-w-4 items-center justify-center rounded-full bg-red-600 px-1 text-[10px] font-bold leading-4 text-white shadow-xs"
          >
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        )}
      </button>

      {open && (
        <section
          id={panelId}
          data-testid="notification-bell-panel"
          aria-label={copy.title}
          className="fixed left-2 right-2 top-15 z-50 flex max-h-[75dvh] flex-col overflow-hidden rounded-xl border border-border bg-card text-card-foreground shadow-2xl sm:absolute sm:left-auto sm:right-0 sm:top-full sm:mt-2 sm:w-96"
        >
          <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-bold text-foreground">{copy.title}</h2>
              {unreadCount > 0 && (
                <span className="rounded-full bg-teal-500/15 px-2 py-0.5 text-[11px] font-semibold text-teal-700 dark:text-teal-300">
                  {unreadCount}
                </span>
              )}
            </div>
            <button
              type="button"
              data-testid="notification-mark-all-read"
              disabled={unreadCount === 0 || busyAll}
              onClick={() => void handleMarkAllRead()}
              className="inline-flex cursor-pointer items-center gap-1 rounded-md px-2 py-1 text-xs font-semibold text-teal-700 transition hover:bg-muted disabled:cursor-not-allowed disabled:opacity-40 dark:text-teal-300"
            >
              <CheckCheck className="size-3.5" aria-hidden />
              <span>{copy.markAllRead}</span>
            </button>
          </div>

          <div
            role="tablist"
            aria-label={copy.title}
            className="flex items-center gap-1 border-b border-border px-3 py-2"
          >
            {(
              [
                ["all", copy.filterAll],
                ["sos", copy.filterSos],
                ["alerts", copy.filterAlerts],
                ["system", copy.filterSystem],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={filter === key}
                onClick={() => setFilter(key)}
                className={cn(
                  "cursor-pointer rounded-full px-2.5 py-1 text-xs font-medium transition-colors",
                  filter === key
                    ? "bg-teal-600 text-white dark:bg-teal-500 dark:text-slate-950"
                    : "text-muted-foreground hover:bg-muted hover:text-foreground",
                )}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="flex-1 overflow-y-auto divide-y divide-border">
            {loading && (
              <div className="flex items-center justify-center gap-2 px-4 py-8 text-xs text-muted-foreground">
                <Loader2 className="size-4 animate-spin" aria-hidden />
                <span>{copy.loading}</span>
              </div>
            )}

            {!loading && error && (
              <div className="space-y-2 px-4 py-6 text-center text-xs text-muted-foreground">
                <p>{copy.error}</p>
                <button
                  type="button"
                  onClick={() => void load(true)}
                  className="cursor-pointer rounded-md border border-border px-3 py-1.5 font-semibold text-foreground hover:bg-muted"
                >
                  {copy.retry}
                </button>
              </div>
            )}

            {!loading && !error && filtered.length === 0 && (
              <p className="px-4 py-8 text-center text-xs leading-relaxed text-muted-foreground">
                {copy.empty}
              </p>
            )}

            {!loading &&
              !error &&
              filtered.map((item) => {
                const cat = (item.category || "").toUpperCase();
                const isSos = cat === "SOS";
                const isSystem = cat === "SYSTEM";
                const catLabel = isSos
                  ? copy.catSos
                  : isSystem
                    ? copy.catSystem
                    : copy.catAlert;
                const Icon = isSos ? ShieldAlert : isSystem ? Info : AlertTriangle;
                const iconTone = isSos
                  ? "text-red-600 dark:text-red-400"
                  : isSystem
                    ? "text-teal-600 dark:text-teal-400"
                    : "text-amber-600 dark:text-amber-400";

                return (
                  <article
                    key={item.id}
                    data-testid="notification-item"
                    data-read={item.is_read ? "true" : "false"}
                    className={cn(
                      "px-4 py-3 transition-colors",
                      item.is_read
                        ? "bg-card"
                        : "bg-teal-500/[0.07] dark:bg-teal-500/10",
                    )}
                  >
                    <div className="flex items-start gap-2.5">
                      <Icon className={cn("mt-0.5 size-4 shrink-0", iconTone)} aria-hidden />
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                            {!item.is_read && (
                              <span
                                aria-label={copy.unreadLabel}
                                className={cn(
                                  "inline-block size-2 rounded-full",
                                  isSos ? "bg-red-600" : "bg-teal-500",
                                )}
                              />
                            )}
                            {catLabel}
                          </span>
                          <time className="shrink-0 text-[11px] text-muted-foreground">
                            {formatTimestamp(item.timestamp, lang)}
                          </time>
                        </div>
                        <button
                          type="button"
                          onClick={() => void handleOpenItem(item)}
                          className="block w-full cursor-pointer text-left"
                        >
                          <p
                            className={cn(
                              "text-xs leading-snug text-foreground",
                              !item.is_read ? "font-bold" : "font-medium",
                            )}
                          >
                            {item.translated_title || item.title}
                          </p>
                          <p className="mt-0.5 line-clamp-2 text-xs leading-relaxed text-muted-foreground">
                            {item.translated_message || item.message}
                          </p>
                        </button>
                        {!item.is_read && (
                          <div className="pt-1">
                            <button
                              type="button"
                              data-testid="notification-mark-read"
                              disabled={busyId === item.id}
                              onClick={() => void handleMarkRead(item)}
                              className="inline-flex cursor-pointer items-center gap-1 text-[11px] font-semibold text-teal-700 hover:underline disabled:opacity-50 dark:text-teal-300"
                            >
                              <Check className="size-3" aria-hidden />
                              <span>{copy.markRead}</span>
                            </button>
                          </div>
                        )}
                      </div>
                    </div>
                  </article>
                );
              })}
          </div>

          <div className="flex items-center justify-between gap-2 border-t border-border bg-muted/40 px-4 py-2.5 text-xs">
            <Link
              to="/settings/notifications"
              onClick={() => setOpen(false)}
              className="font-semibold text-teal-700 hover:underline dark:text-teal-300"
            >
              {copy.preferencesLink}
            </Link>
            <Link
              to="/alerts"
              onClick={() => setOpen(false)}
              className="font-medium text-muted-foreground hover:text-foreground hover:underline"
            >
              {copy.viewAlertsLink}
            </Link>
          </div>
        </section>
      )}
    </div>
  );
}
