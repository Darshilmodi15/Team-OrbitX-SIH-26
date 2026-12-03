import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { AppShell } from "@/components/orca/AppShell";
import SettingsPage from "@/pages/SettingsPage";
import { I18nProvider } from "@/lib/orca/i18n";
import { ThemeProvider } from "@/lib/orca/theme";
import { markTourCompleted } from "@/lib/orca/tour-copy";

const mockSignOut = vi.fn().mockResolvedValue(undefined);

vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: {
      id: "u-nav-1",
      name: "Darshil Modi",
      email: "darshil@matsya.app",
      role: "user",
      preferredLanguage: "en",
      vesselClass: "standard",
      emailVerified: true,
    },
    location: { coords: { lat: 18.922, lon: 72.8347 }, label: "Mumbai", area: "coastal" },
    signOut: mockSignOut,
    setVesselClass: vi.fn().mockResolvedValue(undefined),
  }),
}));

vi.mock("@/services/api", () => ({
  fetchNotifications: vi.fn().mockResolvedValue({ notifications: [], unread_count: 0 }),
  fetchActiveSessions: vi.fn().mockResolvedValue([]),
  fetchPushConfig: vi.fn().mockResolvedValue({ configured: false, vapid_public_key: null }),
  revokeSessionById: vi.fn(),
  subscribeWebPush: vi.fn(),
  unsubscribeWebPush: vi.fn(),
}));

describe("Decluttered 3-zone navbar, AccountMenu popover, and Settings cleanup", () => {
  beforeEach(() => {
    localStorage.clear();
    markTourCompleted();
    mockSignOut.mockClear();
    document.documentElement.classList.remove("dark");
    document.documentElement.style.removeProperty("font-size");
  });

  afterEach(() => {
    document.documentElement.classList.remove("dark");
    document.documentElement.style.removeProperty("font-size");
  });

  it("keeps the top bar clean and houses Text Size, Settings, FAQ, Feedback, and Sign out in AccountMenu", async () => {
    const user = userEvent.setup();

    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <ThemeProvider>
          <I18nProvider>
            <AppShell>
              <div>Dashboard body</div>
            </AppShell>
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    const header = screen.getByRole("banner");
    // Top-level utility controls: Language, Theme, NotificationBell, AccountMenu (no top-level T / ? / Feedback / Settings clutter)
    expect(header.querySelector("[data-language-trigger]")).not.toBeNull();
    expect(header.querySelector("[data-theme-toggle]")).not.toBeNull();
    expect(header.querySelector('[data-testid="notification-bell-trigger"]')).not.toBeNull();
    expect(header.querySelector("[data-account-menu-trigger]")).not.toBeNull();
    expect(header.querySelector("[data-appearance-trigger]")).toBeNull();
    expect(header.querySelector('[data-tour="nav-faq"]')).toBeNull();
    expect(header.querySelector('[data-tour="nav-feedback"]')).toBeNull();

    // Open Account & menu popover
    const trigger = screen.getByRole("button", { name: /^Account & menu$/i });
    expect(trigger).toHaveTextContent("DM");
    await user.click(trigger);

    const panel = screen.getByTestId("account-menu-panel");
    expect(panel).toBeVisible();
    expect(panel).toHaveTextContent("Darshil Modi");
    expect(panel).toHaveTextContent("darshil@matsya.app");

    // Inline text-size adjustment works directly inside the popover
    await user.click(screen.getByRole("button", { name: "Larger text" }));
    expect(document.documentElement.style.fontSize).toBe("112.5%");
    await user.click(screen.getByRole("button", { name: "Reset" }));
    expect(document.documentElement.style.fontSize).toBe("100%");

    // Settings, FAQ, Feedback, and Sign out are all reachable inside AccountMenu
    expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute("href", "/settings");
    expect(screen.getAllByRole("link", { name: "FAQ" })[0]).toHaveAttribute("href", "/faq");
    expect(screen.getByRole("button", { name: /Sign out/i })).toBeInTheDocument();

    // Escape closes the popover and returns focus to trigger
    await user.keyboard("{Escape}");
    expect(screen.queryByTestId("account-menu-panel")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("omits the duplicate Appearance (Theme & Text size) card from SettingsPage", () => {
    render(
      <MemoryRouter initialEntries={["/settings"]}>
        <ThemeProvider>
          <I18nProvider>
            <SettingsPage />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    expect(screen.getByRole("heading", { name: "Settings" })).toBeInTheDocument();
    expect(screen.getByText("Vessel Operating Profile")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Light mode" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Dark mode" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "System default" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Larger text" })).not.toBeInTheDocument();
  });
});
