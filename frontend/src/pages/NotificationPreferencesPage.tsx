import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, Bell, Loader2, Lock, Mail, ShieldCheck } from "lucide-react";
import { AppShell } from "@/components/orca/AppShell";
import { SEO } from "@/components/SEO";
import { useI18n } from "@/lib/orca/i18n";
import { notificationPrefsCopy } from "@/lib/orca/notification-prefs-copy";
import {
  getBrowserNotificationPermission,
  setBrowserChatNotificationsEnabled,
} from "@/lib/orca/browser-notifications";
import {
  fetchNotificationPreferences,
  updateNotificationPreferences,
  type NotificationPreferencesResponse,
} from "@/services/api";

export default function NotificationPreferencesPage() {
  const { lang } = useI18n();
  const copy = notificationPrefsCopy[lang] ?? notificationPrefsCopy.en;

  const [prefs, setPrefs] = useState<NotificationPreferencesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedNotice, setSavedNotice] = useState(false);
  const [browserPermission, setBrowserPermission] = useState(() =>
    getBrowserNotificationPermission(),
  );

  useEffect(() => {
    let cancelled = false;
    fetchNotificationPreferences()
      .then((data) => {
        if (!cancelled) {
          setPrefs(data);
          setBrowserChatNotificationsEnabled(data.browser_chat_notifications_enabled);
          setError(null);
        }
      })
      .catch(() => {
        if (!cancelled) setError(copy.loadError);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [copy.loadError]);

  async function toggleField(
    field: "product_emails_enabled" | "browser_chat_notifications_enabled",
    nextValue: boolean,
  ) {
    if (!prefs) return;
    setSaving(true);
    setSavedNotice(false);
    setError(null);
    try {
      const updated = await updateNotificationPreferences({ [field]: nextValue });
      setPrefs(updated);
      if (field === "browser_chat_notifications_enabled") {
        setBrowserChatNotificationsEnabled(updated.browser_chat_notifications_enabled);
        if (
          updated.browser_chat_notifications_enabled &&
          typeof window !== "undefined" &&
          typeof window.Notification === "function" &&
          window.Notification.permission === "default"
        ) {
          try {
            const perm = await window.Notification.requestPermission();
            setBrowserPermission(perm);
          } catch {
            // user dismissed or browser blocked prompt
          }
        } else {
          setBrowserPermission(getBrowserNotificationPermission());
        }
      }
      setSavedNotice(true);
    } catch {
      setError(copy.loadError);
    } finally {
      setSaving(false);
    }
  }

  return (
    <AppShell>
      <SEO
        title={`${copy.pageTitle} | Matsya`}
        description="Manage optional product emails and browser chat notifications while keeping essential security and SOS receipts active."
      />
      <div className="max-w-2xl space-y-5">
        <Link
          to="/settings"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-secondary hover:underline underline-offset-2"
        >
          <ArrowLeft className="size-3.5" aria-hidden />
          {copy.backToSettings}
        </Link>

        <div>
          <h1 className="text-xl font-semibold text-foreground">{copy.pageTitle}</h1>
          <p className="mt-1 text-sm text-muted-foreground">{copy.pageSubtitle}</p>
        </div>

        {loading ? (
          <div className="flex items-center gap-2 rounded-xl border border-border bg-card p-5 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" aria-hidden />
            <span>Loading…</span>
          </div>
        ) : (
          <>
            {error && (
              <p
                role="alert"
                className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-600 dark:text-rose-300"
              >
                {error}
              </p>
            )}

            <section className="rounded-xl border border-border bg-card p-5 shadow-xs space-y-4">
              <div className="flex items-center gap-2">
                <Mail className="size-4 text-secondary" aria-hidden />
                <h2 className="text-sm font-semibold text-foreground">{copy.emailSectionTitle}</h2>
              </div>

              {/* Locked: Security emails */}
              <div className="flex items-start justify-between gap-3 rounded-lg border border-border bg-muted/30 p-3.5">
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <ShieldCheck className="size-4 text-teal-500" aria-hidden />
                    <span className="text-sm font-semibold text-foreground">{copy.securityTitle}</span>
                  </div>
                  <p className="text-xs text-muted-foreground">{copy.securityDesc}</p>
                </div>
                <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-teal-500/40 bg-teal-500/10 px-2.5 py-1 text-[11px] font-semibold text-teal-700 dark:text-teal-300">
                  <Lock className="size-3" aria-hidden />
                  {copy.alwaysOnBadge}
                </span>
              </div>

              {/* Locked: Transactional / SOS emails */}
              <div className="flex items-start justify-between gap-3 rounded-lg border border-border bg-muted/30 p-3.5">
                <div className="space-y-1">
                  <span className="block text-sm font-semibold text-foreground">{copy.transactionalTitle}</span>
                  <p className="text-xs text-muted-foreground">{copy.transactionalDesc}</p>
                </div>
                <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-teal-500/40 bg-teal-500/10 px-2.5 py-1 text-[11px] font-semibold text-teal-700 dark:text-teal-300">
                  <Lock className="size-3" aria-hidden />
                  {copy.alwaysOnBadge}
                </span>
              </div>

              {/* Mutable: Product emails ONLY */}
              <div className="flex items-start justify-between gap-3 rounded-lg border border-border bg-background p-3.5">
                <div className="space-y-1">
                  <label htmlFor="pref-product-emails" className="block text-sm font-semibold text-foreground">
                    {copy.productTitle}
                  </label>
                  <p className="text-xs text-muted-foreground">{copy.productDesc}</p>
                </div>
                <button
                  id="pref-product-emails"
                  type="button"
                  role="switch"
                  aria-checked={prefs?.product_emails_enabled ?? true}
                  disabled={saving || !prefs}
                  onClick={() => void toggleField("product_emails_enabled", !(prefs?.product_emails_enabled ?? true))}
                  className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border transition-colors disabled:opacity-50 ${
                    (prefs?.product_emails_enabled ?? true)
                      ? "border-teal-600 bg-teal-500"
                      : "border-border bg-muted"
                  }`}
                >
                  <span
                    className={`inline-block size-4 rounded-full bg-white shadow transition-transform ${
                      (prefs?.product_emails_enabled ?? true) ? "translate-x-5" : "translate-x-1"
                    }`}
                  />
                </button>
              </div>
            </section>

            <section className="rounded-xl border border-border bg-card p-5 shadow-xs space-y-4">
              <div className="flex items-center gap-2">
                <Bell className="size-4 text-secondary" aria-hidden />
                <h2 className="text-sm font-semibold text-foreground">{copy.browserSectionTitle}</h2>
              </div>

              <div className="flex items-start justify-between gap-3 rounded-lg border border-border bg-background p-3.5">
                <div className="space-y-1">
                  <label htmlFor="pref-browser-chat" className="block text-sm font-semibold text-foreground">
                    {copy.browserChatTitle}
                  </label>
                  <p className="text-xs text-muted-foreground">{copy.browserChatDesc}</p>
                  {browserPermission === "denied" && (
                    <p className="text-[11px] font-medium text-amber-700 dark:text-amber-300">
                      Browser notifications are currently blocked in your browser site settings.
                    </p>
                  )}
                </div>
                <button
                  id="pref-browser-chat"
                  type="button"
                  role="switch"
                  aria-checked={prefs?.browser_chat_notifications_enabled ?? true}
                  disabled={saving || !prefs}
                  onClick={() =>
                    void toggleField(
                      "browser_chat_notifications_enabled",
                      !(prefs?.browser_chat_notifications_enabled ?? true),
                    )
                  }
                  className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border transition-colors disabled:opacity-50 ${
                    (prefs?.browser_chat_notifications_enabled ?? true)
                      ? "border-teal-600 bg-teal-500"
                      : "border-border bg-muted"
                  }`}
                >
                  <span
                    className={`inline-block size-4 rounded-full bg-white shadow transition-transform ${
                      (prefs?.browser_chat_notifications_enabled ?? true) ? "translate-x-5" : "translate-x-1"
                    }`}
                  />
                </button>
              </div>
            </section>

            {savedNotice && (
              <p role="status" className="text-xs font-semibold text-teal-600 dark:text-teal-300">
                {copy.savedStatus}
              </p>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}
