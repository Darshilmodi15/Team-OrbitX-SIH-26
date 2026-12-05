import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import OperationsPage from "@/pages/OperationsPage";
import { I18nProvider } from "@/lib/orca/i18n";
import { ThemeProvider } from "@/lib/orca/theme";

const portalMocks = vi.hoisted(() => ({
  fetchAdminOverview: vi.fn(),
  fetchSystemHealth: vi.fn(),
  fetchAdminUsers: vi.fn(),
  fetchOfficerOverview: vi.fn(),
  updateUserRole: vi.fn(),
}));

vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: { id: "admin-1", name: "Super Admin", role: "admin", preferredLanguage: "en" },
    location: { coords: { lat: 18.922, lon: 72.8347 }, label: "Mumbai", area: "coastal" },
  }),
}));

vi.mock("@/services/portal-api", () => ({
  fetchAdminOverview: (...args: unknown[]) => portalMocks.fetchAdminOverview(...args),
  fetchSystemHealth: (...args: unknown[]) => portalMocks.fetchSystemHealth(...args),
  fetchAdminUsers: (...args: unknown[]) => portalMocks.fetchAdminUsers(...args),
  fetchOfficerOverview: (...args: unknown[]) => portalMocks.fetchOfficerOverview(...args),
  updateUserRole: (...args: unknown[]) => portalMocks.updateUserRole(...args),
}));

vi.mock("@/services/api", () => ({
  fetchActiveSos: vi.fn().mockResolvedValue([]),
  fetchGovernmentAnnouncements: vi.fn().mockResolvedValue([]),
  publishGovernmentAnnouncement: vi.fn(),
  updateSOSStatus: vi.fn(),
  fetchNotifications: vi.fn().mockResolvedValue({ unread_count: 0, notifications: [] }),
}));

describe("I3: Admin Portal failed-login metrics and recent failures table", () => {
  beforeEach(() => {
    localStorage.setItem("matsya.guided_tour.completed.v1", "1");
    portalMocks.fetchAdminOverview.mockResolvedValue({
      portal: "admin",
      total_users: 42,
      verified_email_users: 39,
      unverified_email_users: 3,
      failed_logins_24h: 7,
      failed_logins_1h: 2,
      recent_failed_logins: [
        {
          id: "fl-1",
          endpoint: "login",
          reason_code: "INVALID_CREDENTIALS",
          identifier_masked: "r***h@matsya.app",
          ip_address: "203.0.113.10",
          created_at: "2026-12-02T14:30:00Z",
        },
        {
          id: "fl-2",
          endpoint: "portal_login",
          reason_code: "PORTAL_ROLE_FORBIDDEN",
          identifier_masked: "f***r@example.com",
          ip_address: "198.51.100.4",
          created_at: "2026-12-02T14:15:00Z",
        },
      ],
    });
    portalMocks.fetchSystemHealth.mockResolvedValue({
      overall_status: "HEALTHY",
      registered_users_count: 42,
      services: [],
    });
    portalMocks.fetchAdminUsers.mockResolvedValue([]);
  });

  it("renders failed-login 24h KPI card and recent failures with reason codes", async () => {
    render(
      <MemoryRouter initialEntries={["/admin"]}>
        <ThemeProvider>
          <I18nProvider>
            <OperationsPage />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    const card = await screen.findByTestId("admin-failed-logins-card");
    expect(card).toHaveTextContent("Failed logins (24h)");
    expect(card).toHaveTextContent("7");
    expect(card).toHaveTextContent("2 in last 1h");

    const section = await screen.findByTestId("admin-recent-failed-logins");
    expect(within(section).getByText("INVALID_CREDENTIALS")).toBeInTheDocument();
    expect(within(section).getByText("PORTAL_ROLE_FORBIDDEN")).toBeInTheDocument();
    expect(within(section).getByText("r***h@matsya.app")).toBeInTheDocument();

    const statusLink = screen.getByTestId("admin-status-page-link");
    expect(statusLink).toHaveAttribute("href", "https://status.matsya.app");
    expect(statusLink).toHaveAttribute("target", "_blank");
    expect(statusLink).toHaveAttribute("rel", "noopener noreferrer");
  });
});
