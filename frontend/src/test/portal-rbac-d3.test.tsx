import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, Navigate, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/orca/i18n";

const mocks = vi.hoisted(() => ({
  user: null as null | { id: string; name: string; role: "user" | "government" | "admin"; operationalRegion?: string },
  fetchAdminOverview: vi.fn(),
  fetchOfficerOverview: vi.fn(),
  fetchSystemHealth: vi.fn(),
  fetchAdminUsers: vi.fn(),
  fetchActiveSos: vi.fn(),
  fetchGovernmentAnnouncements: vi.fn(),
  publishGovernmentAnnouncement: vi.fn(),
  updateUserRole: vi.fn(),
  updateSOSStatus: vi.fn(),
}));

vi.mock("@/components/orca/AppShell", () => ({ AppShell: ({ children }: any) => <>{children}</> }));
vi.mock("@/components/SEO", () => ({ SEO: () => null }));
vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: mocks.user,
    ready: true,
    sessionExpired: false,
    sessionError: false,
    retrySession: vi.fn(),
    location: null,
  }),
}));
vi.mock("@/services/api", () => ({
  fetchActiveSos: mocks.fetchActiveSos,
  fetchGovernmentAnnouncements: mocks.fetchGovernmentAnnouncements,
  publishGovernmentAnnouncement: mocks.publishGovernmentAnnouncement,
  updateSOSStatus: mocks.updateSOSStatus,
}));
vi.mock("@/services/portal-api", () => ({
  fetchAdminOverview: mocks.fetchAdminOverview,
  fetchOfficerOverview: mocks.fetchOfficerOverview,
  fetchSystemHealth: mocks.fetchSystemHealth,
  fetchAdminUsers: mocks.fetchAdminUsers,
  updateUserRole: mocks.updateUserRole,
}));

import OperationsPage from "@/pages/OperationsPage";

function RoleGateHarness({ roles, children }: { roles: Array<"user" | "government" | "admin">; children: React.ReactNode }) {
  const { pathname } = useLocation();
  if (!mocks.user) return <Navigate to="/login" state={{ from: pathname }} replace />;
  if (roles.includes(mocks.user.role)) return <>{children}</>;
  const fallback = mocks.user.role === "admin" ? "/admin" : mocks.user.role === "government" ? "/officer" : "/dashboard";
  return <Navigate to={fallback} replace />;
}

function renderPortalAt(route: "/admin" | "/officer") {
  return render(
    <I18nProvider>
      <MemoryRouter initialEntries={[route]}>
        <Routes>
          <Route path="/login" element={<div>Login Page</div>} />
          <Route path="/dashboard" element={<div>Fisher Dashboard</div>} />
          <Route path="/officer" element={<RoleGateHarness roles={["government"]}><OperationsPage /></RoleGateHarness>} />
          <Route path="/admin" element={<RoleGateHarness roles={["admin"]}><OperationsPage /></RoleGateHarness>} />
        </Routes>
      </MemoryRouter>
    </I18nProvider>,
  );
}

describe("Admin & Officer portal RBAC matrix and latest features (D3)", () => {
  beforeEach(() => {
    localStorage.setItem("orca.lang", "en");
    mocks.fetchAdminOverview.mockReset().mockResolvedValue({
      portal: "admin",
      total_users: 4,
      verified_email_users: 3,
      unverified_email_users: 1,
    });
    mocks.fetchOfficerOverview.mockReset().mockResolvedValue({
      portal: "officer",
      operational_region: "Gujarat",
      active_sos_count: 0,
      active_announcements_count: 1,
    });
    mocks.fetchSystemHealth.mockReset().mockResolvedValue({ overall_status: "HEALTHY", registered_users_count: 4, services: [] });
    mocks.fetchAdminUsers.mockReset().mockResolvedValue([
      { id: "u-1", name: "Captain Koli", role: "USER", email: "koli@example.com", email_verified: true, mobile_number: "+919825011223", phone_verified: false },
    ]);
    mocks.fetchActiveSos.mockReset().mockResolvedValue([]);
    mocks.fetchGovernmentAnnouncements.mockReset().mockResolvedValue([]);
    mocks.publishGovernmentAnnouncement.mockReset();
    mocks.updateUserRole.mockReset();
  });

  it("redirects logged-out visitors from both /admin and /officer to /login without loading data", () => {
    mocks.user = null;
    const v1 = renderPortalAt("/admin");
    expect(screen.getByText("Login Page")).toBeInTheDocument();
    expect(mocks.fetchAdminOverview).not.toHaveBeenCalled();
    v1.unmount();

    renderPortalAt("/officer");
    expect(screen.getByText("Login Page")).toBeInTheDocument();
    expect(mocks.fetchOfficerOverview).not.toHaveBeenCalled();
  });

  it("redirects normal USER accounts from both /admin and /officer to /dashboard without loading data", () => {
    mocks.user = { id: "u1", name: "Fisher", role: "user" };
    const v1 = renderPortalAt("/admin");
    expect(screen.getByText("Fisher Dashboard")).toBeInTheDocument();
    expect(mocks.fetchAdminUsers).not.toHaveBeenCalled();
    v1.unmount();

    renderPortalAt("/officer");
    expect(screen.getByText("Fisher Dashboard")).toBeInTheDocument();
    expect(mocks.fetchOfficerOverview).not.toHaveBeenCalled();
  });

  it("redirects OFFICER away from /admin and allows /officer with advisory publishing", async () => {
    mocks.user = { id: "off1", name: "Officer Priya", role: "government", operationalRegion: "Gujarat" };
    const v1 = renderPortalAt("/admin");
    expect(await screen.findByRole("heading", { level: 1, name: /Operational overview/i })).toBeInTheDocument();
    expect(mocks.fetchAdminUsers).not.toHaveBeenCalled();
    v1.unmount();

    mocks.publishGovernmentAnnouncement.mockResolvedValueOnce({
      id: "GOV-ANN-1",
      title: "High Swell Advisory",
      state_or_national: "Gujarat",
      publish_date: "2026-11-29",
      summary: "Waves above 2.5m expected along Gujarat coast.",
    });

    renderPortalAt("/officer");
    expect(await screen.findByText(/Publish Official Coastal Advisory/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Advisory title/i), { target: { value: "High Swell Advisory" } });
    fireEvent.change(screen.getByLabelText(/^Summary$/i), { target: { value: "Waves above 2.5m expected along Gujarat coast." } });
    fireEvent.change(screen.getByLabelText(/Full advisory text/i), {
      target: { value: "Small country craft should remain in port until sea conditions stabilize." },
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Publish Advisory/i }));
    });
    expect(mocks.publishGovernmentAnnouncement).toHaveBeenCalledTimes(1);
    expect(await screen.findByText(/Published official advisory: High Swell Advisory/i)).toBeInTheDocument();
  });

  it("redirects ADMIN away from /officer and supports role management on /admin", async () => {
    mocks.user = { id: "adm1", name: "Matsya Admin", role: "admin" };
    mocks.updateUserRole.mockResolvedValueOnce({ id: "u-1", name: "Captain Koli", role: "GOVERNMENT" });

    const v1 = renderPortalAt("/officer");
    expect(await screen.findByRole("heading", { level: 1, name: /System overview/i })).toBeInTheDocument();
    expect(mocks.fetchOfficerOverview).not.toHaveBeenCalled();
    v1.unmount();

    renderPortalAt("/admin");
    expect(await screen.findByText(/3 verified email/i)).toBeInTheDocument();
    const roleSelect = await screen.findByLabelText(/Role for Captain Koli/i);
    await act(async () => {
      fireEvent.change(roleSelect, { target: { value: "GOVERNMENT" } });
    });
    expect(mocks.updateUserRole).toHaveBeenCalledWith("u-1", "GOVERNMENT");
  });

  it("locks out the portal with Access Denied (403) if the backend rejects a tampered client role", async () => {
    mocks.user = { id: "tampered", name: "Tampered", role: "admin" };
    mocks.fetchAdminOverview.mockRejectedValueOnce(Object.assign(new Error("Forbidden"), { status: 403 }));
    mocks.fetchSystemHealth.mockRejectedValueOnce(Object.assign(new Error("Forbidden"), { status: 403 }));
    mocks.fetchAdminUsers.mockRejectedValueOnce(Object.assign(new Error("Forbidden"), { status: 403 }));

    renderPortalAt("/admin");
    await waitFor(() => expect(screen.getByRole("heading", { name: /Access denied \(403\)/i })).toBeInTheDocument());
    expect(screen.queryByText(/Captain Koli/i)).toBeNull();
  });
});
