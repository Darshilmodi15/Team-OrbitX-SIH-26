import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Activity, ExternalLink } from "lucide-react";
import { IncidentCard } from "@/components/orca/IncidentCard";
import { SEO } from "@/components/SEO";
import { AppShell } from "@/components/orca/AppShell";
import { getLocalizedAppName, POWERED_BY, STATUS_PAGE_URL } from "@/lib/brand";
import { useSession } from "@/lib/orca/session";
import { useI18n, type TKey } from "@/lib/orca/i18n";
import {
  fetchActiveSos,
  fetchGovernmentAnnouncements,
  publishGovernmentAnnouncement,
  updateSOSStatus,
} from "@/services/api";
import {
  fetchAdminOverview,
  fetchAdminUsers,
  fetchOfficerOverview,
  fetchSystemHealth,
  updateUserRole,
} from "@/services/portal-api";

type Service = {
  service_name: string;
  service_id?: string;
  real_data_arriving?: boolean;
  status: string;
  provider?: string;
  last_checked?: string;
  last_successful_response?: string;
  last_failure?: string;
  last_error_summary?: string;
  last_failure_reason?: string;
  http_status?: number;
  data_mode?: string;
  data_timestamp?: string;
};

type SosIncident = {
  sos_id: string;
  status: string;
  broadcast_timestamp?: string;
  assigned_mrcc?: string;
  mayday_message?: string;
  recorded_telemetry?: Record<string, any>;
};

type Announcement = {
  id: string;
  title: string;
  issuing_authority: string;
  state_or_national: string;
  publish_date: string;
  summary: string;
  category: string;
  is_urgent?: boolean;
};

const ANNOUNCEMENT_CATEGORIES = [
  "General Fisheries Advisory",
  "Monsoon Fishing Ban",
  "Cyclone & Storm Surge Warning",
  "Maritime Security & IMBL",
  "PMMSY Welfare & Subsidies",
] as const;

export default function OperationsPage() {
  const { user, location } = useSession();
  const { t, lang } = useI18n();
  const [overview, setOverview] = useState<Record<string, any> | null>(null);
  const [health, setHealth] = useState<any>(null);
  const [users, setUsers] = useState<any[] | null>(null);
  const [sos, setSos] = useState<SosIncident[] | null>(null);
  const [announcements, setAnnouncements] = useState<Announcement[] | null>(null);
  const [accessDenied, setAccessDenied] = useState(false);
  const [statusFilter, setStatusFilter] = useState<"ALL" | "RECEIVED" | "RESPONDING">("ALL");
  const [updatingSosId, setUpdatingSosId] = useState<string | null>(null);
  const [updatingRoleUserId, setUpdatingRoleUserId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [revision, setRevision] = useState(0);

  // Officer/Admin advisory publisher state
  const [advisoryForm, setAdvisoryForm] = useState({
    title: "",
    issuing_authority: "State Directorate of Fisheries",
    state_or_national: user?.operationalRegion || "National",
    category: "General Fisheries Advisory",
    summary: "",
    full_text: "",
    is_urgent: false,
  });
  const [publishingAdvisory, setPublishingAdvisory] = useState(false);

  const admin = user?.role === "admin";
  const officer = user?.role === "government";

  useEffect(() => {
    let cancelled = false;
    const isForbidden = (err: unknown) =>
      Boolean(
        err &&
          typeof err === "object" &&
          "status" in err &&
          ((err as { status?: number }).status === 401 ||
            (err as { status?: number }).status === 403),
      );

    const run = (
      key: string,
      request: Promise<any> | undefined,
      receive: (value: any) => void,
      enforceGate = false,
    ) => {
      if (!request) return Promise.resolve();
      return request
        .then((value) => {
          if (!cancelled) {
            setErrors((previous) => previous.filter((item) => item !== key));
            receive(value);
          }
        })
        .catch((err) => {
          if (cancelled) return;
          if (enforceGate && isForbidden(err)) {
            setAccessDenied(true);
            setHealth(null);
            setUsers(null);
            setSos(null);
            setOverview(null);
            return;
          }
          setErrors((previous) => (previous.includes(key) ? previous : [...previous, key]));
        });
    };

    if (admin) {
      void run("ops.system", fetchAdminOverview(), setOverview, true);
      void run("ops.health", fetchSystemHealth(), setHealth, true);
      void run("ops.accounts", fetchAdminUsers(), setUsers, true);
      void run("ops.sos", fetchActiveSos(), setSos);
      void run("ops.announcements", fetchGovernmentAnnouncements(), setAnnouncements);
    } else if (officer) {
      void run("ops.overview", fetchOfficerOverview(), setOverview, true);
      void run("ops.sos", fetchActiveSos(), setSos, true);
      void run("ops.announcements", fetchGovernmentAnnouncements(), setAnnouncements);
    }

    return () => {
      cancelled = true;
    };
  }, [admin, officer, user?.id, revision]);

  const effectiveAccessDenied = accessDenied || (!admin && !officer);

  useEffect(() => {
    if (!user?.id || effectiveAccessDenied) return;
    let cancelled = false;
    const refreshSos = () => {
      fetchActiveSos()
        .then((records) => {
          if (!cancelled && records) setSos(records);
        })
        .catch(() => {});
    };
    if (typeof window !== "undefined") {
      window.addEventListener("storage", refreshSos);
      window.addEventListener("orca:sos_broadcasted", refreshSos);
      const interval = setInterval(refreshSos, 10000);
      return () => {
        cancelled = true;
        window.removeEventListener("storage", refreshSos);
        window.removeEventListener("orca:sos_broadcasted", refreshSos);
        clearInterval(interval);
      };
    }
    return () => {
      cancelled = true;
    };
  }, [user?.id, effectiveAccessDenied]);

  async function handleStatusChange(sosId: string, nextStatus: "RESPONDING" | "RESOLVED") {
    setUpdatingSosId(sosId);
    setActionError(null);
    setActionNotice(null);
    try {
      const updated = await updateSOSStatus(sosId, nextStatus);
      setSos((prev) => {
        if (!prev) return prev;
        if (nextStatus === "RESOLVED") {
          return prev.filter((item) => item.sos_id !== sosId);
        }
        return prev.map((item) =>
          item.sos_id === sosId ? { ...item, ...(updated || {}), status: nextStatus } : item,
        );
      });
    } catch {
      setActionError("Failed to update SOS status. Please retry.");
    } finally {
      setUpdatingSosId(null);
    }
  }

  async function handleRoleChange(userId: string, nextRole: string) {
    setUpdatingRoleUserId(userId);
    setActionError(null);
    setActionNotice(null);
    try {
      const updated = await updateUserRole(userId, nextRole);
      setUsers((prev) =>
        prev ? prev.map((u) => (u.id === userId ? { ...u, ...updated, role: updated.role || nextRole } : u)) : prev,
      );
      setActionNotice(`Updated role for ${updated?.name || "account"} to ${updated?.role || nextRole}.`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to update account role.");
    } finally {
      setUpdatingRoleUserId(null);
    }
  }

  async function handlePublishAdvisory(e: React.FormEvent) {
    e.preventDefault();
    setActionError(null);
    setActionNotice(null);
    if (advisoryForm.title.trim().length < 5) {
      setActionError("Advisory title must be at least 5 characters.");
      return;
    }
    if (advisoryForm.summary.trim().length < 10) {
      setActionError("Advisory summary must be at least 10 characters.");
      return;
    }
    if (advisoryForm.full_text.trim().length < 20) {
      setActionError("Full circular text must be at least 20 characters.");
      return;
    }
    setPublishingAdvisory(true);
    try {
      const created = await publishGovernmentAnnouncement({
        title: advisoryForm.title.trim(),
        issuing_authority: advisoryForm.issuing_authority.trim() || "State Directorate of Fisheries",
        state_or_national: advisoryForm.state_or_national.trim() || "National",
        category: advisoryForm.category,
        summary: advisoryForm.summary.trim(),
        full_text: advisoryForm.full_text.trim(),
        is_urgent: advisoryForm.is_urgent,
      });
      setAnnouncements((prev) => [created, ...(prev || [])]);
      setAdvisoryForm((prev) => ({ ...prev, title: "", summary: "", full_text: "", is_urgent: false }));
      setActionNotice(`Published official advisory: ${created?.title || advisoryForm.title.trim()}`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to publish official advisory.");
    } finally {
      setPublishingAdvisory(false);
    }
  }

  const state = (value: string): string =>
    t(
      (
        {
          HEALTHY: "health.healthy",
          DEGRADED: "health.degraded",
          DOWN: "health.down",
          UNKNOWN: "health.unknown",
        } as Record<string, TKey>
      )[value] || "chat.unavailable",
    );

  const date = (value?: string) => {
    if (!value) return t("chat.unavailable");
    const ts = Date.parse(value);
    return Number.isFinite(ts) ? new Date(ts).toLocaleString(lang) : t("chat.unavailable");
  };

  const metric = (label: TKey, value: ReactNode, subtext?: string) => (
    <div className="rounded-xl border border-border bg-card p-5">
      <p className="text-sm text-muted-foreground">{t(label)}</p>
      <p className="mt-2 text-2xl font-bold">{value ?? t("chat.unavailable")}</p>
      {subtext && <p className="mt-1 text-xs text-muted-foreground">{subtext}</p>}
    </div>
  );

  const visibleSos =
    sos?.filter((item) => statusFilter === "ALL" || item.status === statusFilter) ?? null;

  if (effectiveAccessDenied) {
    return (
      <AppShell>
        <SEO title="Access Denied | Matsya" description="Restricted portal access." />
        <section role="alert" className="mx-auto max-w-lg rounded-xl border border-rose-500/40 bg-rose-500/5 p-6 space-y-3">
          <h1 className="text-xl font-bold text-foreground">Access denied (403)</h1>
          <p className="text-sm text-muted-foreground">
            Your account does not have backend authorization to view this Matsya operational portal.
          </p>
          <Link
            to="/dashboard"
            className="inline-flex min-h-10 items-center rounded-md border border-border bg-card px-4 text-sm font-semibold text-foreground hover:bg-muted"
          >
            Return to dashboard
          </Link>
        </section>
      </AppShell>
    );
  }

  return (
    <AppShell>
      <SEO
        title={`${t(admin ? "ops.system" : "ops.overview")} | ${admin ? "Matsya Admin Portal" : "Matsya Officer Portal"}`}
        description={t(admin ? "ops.health" : "ops.region")}
      />
      <section className="space-y-5">
        <div className="flex flex-wrap justify-between gap-3">
          <div>
            <p className="text-sm font-semibold text-teal-600 dark:text-teal-400">
              {getLocalizedAppName(lang)} · {t(admin ? "ops.admin" : "ops.officer")}{" "}
              <span className="font-mono text-[11px] font-normal text-muted-foreground">({POWERED_BY})</span>
            </p>
            <h1 className="text-3xl font-bold">{t(admin ? "ops.system" : "ops.overview")}</h1>
          </div>
          <div className="flex flex-wrap items-center gap-2 self-start">
            {admin && (
              <a
                href={STATUS_PAGE_URL}
                target="_blank"
                rel="noopener noreferrer"
                data-testid="admin-status-page-link"
                className="inline-flex items-center gap-1.5 rounded-md border border-teal-500/40 bg-teal-500/10 px-3.5 py-2 text-sm font-medium text-teal-700 transition-colors hover:bg-teal-500/20 dark:text-teal-300"
              >
                <Activity className="size-4" aria-hidden />
                <span>Live Status Page</span>
                <ExternalLink className="size-3.5 opacity-80" aria-hidden />
              </a>
            )}
            <button
              className="rounded-md border border-border px-4 py-2 text-sm font-medium hover:bg-muted"
              onClick={() => {
                setErrors([]);
                setActionError(null);
                setActionNotice(null);
                setAccessDenied(false);
                setOverview(null);
                setHealth(null);
                setUsers(null);
                setSos(null);
                setRevision((value) => value + 1);
              }}
            >
              {t("cta.retry")}
            </button>
          </div>
        </div>

        {!admin && (
          <div className="rounded-xl border border-border bg-card p-4 space-y-2">
            <h2 className="font-semibold">{t("ops.region")}</h2>
            <p>{user?.operationalRegion || overview?.operational_region || location?.label || t("chat.unavailable")}</p>
            <div className="flex flex-wrap gap-4 text-sm">
              <Link className="text-teal-600 dark:text-teal-400 underline" to="/location">
                {t("loc.manual")}
              </Link>
              <Link className="text-teal-600 dark:text-teal-400 underline" to="/map">
                {t("nav.map")}
              </Link>
              <Link className="text-teal-600 dark:text-teal-400 underline" to="/alerts">
                {t("nav.alerts")}
              </Link>
            </div>
          </div>
        )}

        {errors.map((key) => (
          <p role="alert" key={key} className="rounded-xl border border-red-500/40 p-4 text-red-400">
            {key === "ops.announcements" ? "Official advisories" : t(key as TKey)}: {t("state.liveUnavailable")}
          </p>
        ))}

        {actionError && (
          <p role="alert" className="rounded-xl border border-red-500/40 p-4 text-red-400">
            {actionError}
          </p>
        )}

        {actionNotice && (
          <p role="status" className="rounded-xl border border-teal-500/40 bg-teal-500/10 p-4 text-sm text-teal-600 dark:text-teal-300">
            {actionNotice}
          </p>
        )}

        <div className={admin ? "grid gap-4 sm:grid-cols-2 lg:grid-cols-4" : "grid gap-4 sm:grid-cols-2"}>
          {metric("ops.sos", sos?.length)}
          {admin ? (
            <>
              {metric(
                "ops.users",
                health?.registered_users_count ?? overview?.total_users,
                typeof overview?.verified_email_users === "number"
                  ? `${overview.verified_email_users} verified email · ${overview.unverified_email_users ?? 0} pending`
                  : undefined,
              )}
              {metric("ops.system", health ? state(health.overall_status) : undefined)}
              <div className="rounded-xl border border-border bg-card p-5" data-testid="admin-failed-logins-card">
                <p className="text-sm text-muted-foreground">Failed logins (24h)</p>
                <p className="mt-2 text-2xl font-bold">
                  {typeof overview?.failed_logins_24h === "number"
                    ? overview.failed_logins_24h
                    : t("chat.unavailable")}
                </p>
                {typeof overview?.failed_logins_1h === "number" && (
                  <p className="mt-1 text-xs text-muted-foreground">
                    {overview.failed_logins_1h} in last 1h
                  </p>
                )}
              </div>
            </>
          ) : (
            <div className="rounded-xl border border-border bg-card p-5">
              <p className="text-sm text-muted-foreground">Published official advisories</p>
              <p className="mt-2 text-2xl font-bold">
                {announcements?.length ?? overview?.active_announcements_count ?? t("chat.unavailable")}
              </p>
            </div>
          )}
        </div>

        <section className="rounded-xl border border-border bg-card">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border p-4">
            <h2 className="text-lg font-semibold">{t("ops.sos")}</h2>
            {sos && sos.length > 0 && (
              <div className="flex gap-1.5 text-xs" role="group" aria-label="Filter SOS status">
                {(["ALL", "RECEIVED", "RESPONDING"] as const).map((filterVal) => (
                  <button
                    key={filterVal}
                    type="button"
                    aria-pressed={statusFilter === filterVal}
                    onClick={() => setStatusFilter(filterVal)}
                    className={`rounded-md border px-2.5 py-1 font-medium ${
                      statusFilter === filterVal
                        ? "border-secondary bg-secondary/15 text-foreground"
                        : "border-border text-muted-foreground hover:bg-muted"
                    }`}
                  >
                    {filterVal}
                  </button>
                ))}
              </div>
            )}
          </div>
          {visibleSos === null ? (
            <p className="p-4">{t(errors.includes("ops.sos") ? "chat.unavailable" : "state.loading")}</p>
          ) : visibleSos.length === 0 ? (
            <p className="p-6 text-muted-foreground">{t("ops.noSos")}</p>
          ) : (
            <div className="divide-y divide-border">
              {visibleSos.map((s) => (
                <IncidentCard
                  key={s.sos_id}
                  incident={s}
                  updating={updatingSosId === s.sos_id}
                  onStatusChange={handleStatusChange}
                />
              ))}
            </div>
          )}
        </section>

        {admin && users && (
          <section className="rounded-xl border border-border bg-card">
            <h2 className="p-4 text-lg font-semibold">{t("ops.accounts")}</h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr>
                    {["auth.name", "ops.role", "ops.contact"].map((key) => (
                      <th className="p-4" key={key}>
                        {t(key as TKey)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {users.map((u) => (
                    <tr className="border-t border-border" key={u.id}>
                      <td className="p-4">
                        <div className="font-medium text-foreground">{u.name}</div>
                        {u.vessel_class && (
                          <div className="text-[11px] text-muted-foreground">
                            Vessel: {u.vessel_class.replaceAll("_", " ")}
                          </div>
                        )}
                      </td>
                      <td className="p-4">
                        <select
                          aria-label={`Role for ${u.name}`}
                          value={u.role}
                          disabled={updatingRoleUserId === u.id}
                          onChange={(e) => void handleRoleChange(u.id, e.target.value)}
                          className="h-9 max-w-full min-w-0 rounded-md border border-input bg-background px-2 text-xs font-medium text-foreground disabled:opacity-50"
                        >
                          <option value="USER">Fisher (USER)</option>
                          <option value="GOVERNMENT">Officer (GOVERNMENT)</option>
                          <option value="SUPER_ADMIN">Admin (SUPER_ADMIN)</option>
                        </select>
                      </td>
                      <td className="p-4">
                        <div className="space-y-1">
                          {u.email && (
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span>{u.email}</span>
                              {u.email_verified === true ? (
                                <span className="rounded-full border border-teal-500/40 bg-teal-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-teal-600 dark:text-teal-300">
                                  Verified
                                </span>
                              ) : u.email_verified === false ? (
                                <span className="rounded-full border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-amber-700 dark:text-amber-300">
                                  Not verified
                                </span>
                              ) : null}
                            </div>
                          )}
                          {u.mobile_number && (
                            <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                              <span>{u.mobile_number}</span>
                              {!u.phone_verified && (
                                <span className="rounded-full border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-amber-700 dark:text-amber-300">
                                  Not verified
                                </span>
                              )}
                            </div>
                          )}
                          {!u.email && !u.mobile_number && <span>{t("chat.unavailable")}</span>}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {admin && Array.isArray(overview?.recent_failed_logins) && (
          <section
            data-testid="admin-recent-failed-logins"
            className="rounded-xl border border-border bg-card"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border p-4">
              <h2 className="text-lg font-semibold">Recent failed logins</h2>
              <span className="text-xs text-muted-foreground">
                No passwords recorded · Last 24h: {overview.failed_logins_24h ?? 0}
              </span>
            </div>
            {overview.recent_failed_logins.length === 0 ? (
              <p className="p-4 text-sm text-muted-foreground">
                No failed login attempts recorded.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs sm:text-sm">
                  <thead className="border-b border-border bg-muted/40 text-muted-foreground">
                    <tr>
                      <th className="p-3 font-medium">Time</th>
                      <th className="p-3 font-medium">Reason</th>
                      <th className="p-3 font-medium">Endpoint</th>
                      <th className="p-3 font-medium">Account</th>
                      <th className="p-3 font-medium">IP</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {overview.recent_failed_logins.map(
                      (item: {
                        id: string;
                        created_at?: string;
                        reason_code: string;
                        endpoint: string;
                        identifier_masked?: string | null;
                        ip_address?: string | null;
                      }) => (
                        <tr key={item.id}>
                          <td className="whitespace-nowrap p-3 text-muted-foreground">
                            {date(item.created_at)}
                          </td>
                          <td className="p-3">
                            <span className="inline-block rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 font-mono text-[11px] font-semibold text-amber-800 dark:text-amber-300">
                              {item.reason_code}
                            </span>
                          </td>
                          <td className="p-3 font-mono text-xs">{item.endpoint}</td>
                          <td className="p-3 font-mono text-xs">
                            {item.identifier_masked || "—"}
                          </td>
                          <td className="p-3 font-mono text-xs text-muted-foreground">
                            {item.ip_address || "—"}
                          </td>
                        </tr>
                      ),
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )}

        {admin && health?.services && (
          <section className="rounded-xl border border-border bg-card">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border p-4">
              <h2 className="text-lg font-semibold">{t("ops.health")}</h2>
              <a
                href={STATUS_PAGE_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-teal-700 hover:underline dark:text-teal-300"
              >
                <span>status.matsya.app</span>
                <ExternalLink className="size-3.5" aria-hidden />
              </a>
            </div>
            <div className="divide-y divide-border">
              {health.services.map((s: Service) => (
                <article key={s.service_name} className="space-y-3 p-4">
                  <div className="flex flex-wrap justify-between gap-2">
                    <strong>
                      {s.provider} · {t(`health.service.${s.service_id}` as TKey)}
                    </strong>
                    <span>{state(s.status)}</span>
                  </div>
                  <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
                    {(
                      [
                        ["health.receiving", t(s.real_data_arriving ? "health.receivingYes" : "health.receivingNo")],
                        ["health.checked", date(s.last_checked)],
                        ["health.success", date(s.last_successful_response)],
                        ["health.failure", date(s.last_failure)],
                        [
                          "health.mode",
                          t(
                            s.data_mode === "live"
                              ? "state.live"
                              : s.data_mode === "fallback"
                                ? "health.fallback"
                                : s.data_mode === "stale"
                                  ? "health.stale"
                                  : "chat.unavailable",
                          ),
                        ],
                        ["state.updated", date(s.data_timestamp)],
                      ] as Array<[TKey, string]>
                    ).map(([label, value]) => (
                      <div key={label}>
                        <dt className="text-muted-foreground">{t(label)}</dt>
                        <dd>{value}</dd>
                      </div>
                    ))}
                  </dl>
                  {(s.last_error_summary || s.last_failure_reason || (s.http_status && s.http_status >= 400)) && (
                    <p className="break-words font-mono text-xs text-muted-foreground">
                      {s.last_error_summary === "NOT_YET_VERIFIED"
                        ? t("health.unknown")
                        : [s.last_error_summary, s.last_failure_reason]
                            .filter(Boolean)
                            .filter((value, index, values) => values.indexOf(value) === index)
                            .join(" · ")}
                      {s.http_status ? ` · HTTP ${s.http_status}` : ""}
                    </p>
                  )}
                </article>
              ))}
            </div>
          </section>
        )}

        {/* Officer & Admin Official Advisory Publishing */}
        <section className="rounded-xl border border-border bg-card p-5 space-y-4">
          <div>
            <h2 className="text-lg font-semibold">Publish Official Coastal Advisory</h2>
            <p className="text-xs text-muted-foreground">
              Issued circulars appear immediately in Matsya Alerts for fishers in the selected coastal state or nationwide.
            </p>
          </div>
          <form onSubmit={handlePublishAdvisory} className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="space-y-1 text-xs">
                <span className="font-medium text-foreground">Advisory title</span>
                <input
                  value={advisoryForm.title}
                  onChange={(e) => setAdvisoryForm((f) => ({ ...f, title: e.target.value }))}
                  placeholder="e.g. High Swell Caution for Saurashtra Coast"
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                />
              </label>
              <label className="space-y-1 text-xs">
                <span className="font-medium text-foreground">State or national jurisdiction</span>
                <input
                  value={advisoryForm.state_or_national}
                  onChange={(e) => setAdvisoryForm((f) => ({ ...f, state_or_national: e.target.value }))}
                  placeholder="National or Gujarat"
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                />
              </label>
              <label className="space-y-1 text-xs">
                <span className="font-medium text-foreground">Issuing authority</span>
                <input
                  value={advisoryForm.issuing_authority}
                  onChange={(e) => setAdvisoryForm((f) => ({ ...f, issuing_authority: e.target.value }))}
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                />
              </label>
              <label className="space-y-1 text-xs">
                <span className="font-medium text-foreground">Category</span>
                <select
                  value={advisoryForm.category}
                  onChange={(e) => setAdvisoryForm((f) => ({ ...f, category: e.target.value }))}
                  className="flex h-10 w-full max-w-full min-w-0 rounded-md border border-input bg-background px-3 text-sm"
                >
                  {ANNOUNCEMENT_CATEGORIES.map((cat) => (
                    <option key={cat} value={cat}>
                      {cat}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label className="block space-y-1 text-xs">
              <span className="font-medium text-foreground">Summary</span>
              <input
                value={advisoryForm.summary}
                onChange={(e) => setAdvisoryForm((f) => ({ ...f, summary: e.target.value }))}
                placeholder="Short summary for coastal fishers (min 10 chars)"
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
              />
            </label>
            <label className="block space-y-1 text-xs">
              <span className="font-medium text-foreground">Full advisory text</span>
              <textarea
                rows={3}
                value={advisoryForm.full_text}
                onChange={(e) => setAdvisoryForm((f) => ({ ...f, full_text: e.target.value }))}
                placeholder="Complete advisory details, dates, and safety instructions (min 20 chars)"
                className="w-full rounded-md border border-input bg-background p-3 text-sm"
              />
            </label>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <label className="inline-flex items-center gap-2 text-xs text-foreground">
                <input
                  type="checkbox"
                  checked={advisoryForm.is_urgent}
                  onChange={(e) => setAdvisoryForm((f) => ({ ...f, is_urgent: e.target.checked }))}
                />
                Mark as urgent safety alert
              </label>
              <button
                type="submit"
                disabled={publishingAdvisory}
                className="min-h-10 rounded-md bg-secondary px-4 text-xs font-semibold text-secondary-foreground hover:brightness-110 disabled:opacity-50"
              >
                {publishingAdvisory ? "Publishing..." : "Publish Advisory"}
              </button>
            </div>
          </form>

          {announcements && announcements.length > 0 && (
            <div className="border-t border-border pt-4 space-y-2">
              <h3 className="text-sm font-semibold text-foreground">Active Published Advisories</h3>
              <ul className="divide-y divide-border rounded-lg border border-border">
                {announcements.slice(0, 5).map((item) => (
                  <li key={item.id} className="p-3 text-xs space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <strong className="text-foreground">{item.title}</strong>
                      <span className="text-muted-foreground">
                        {item.state_or_national} · {item.publish_date}
                      </span>
                    </div>
                    <p className="text-muted-foreground">{item.summary}</p>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>

        {!admin && (
          <section className="rounded-xl border border-border p-5">
            <h2 className="font-semibold">{t("ops.communication")}</h2>
            <p className="mt-2 text-muted-foreground">{t("ops.communicationUnavailable")}</p>
          </section>
        )}
      </section>
    </AppShell>
  );
}
