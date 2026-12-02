import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import NotificationPreferencesPage from "@/pages/NotificationPreferencesPage";
import { notificationPrefsCopy } from "@/lib/orca/notification-prefs-copy";
import { I18nProvider, LANGUAGES } from "@/lib/orca/i18n";
import { ThemeProvider } from "@/lib/orca/theme";

const mockFetchPrefs = vi.fn();
const mockUpdatePrefs = vi.fn();

vi.mock("@/services/api", () => ({
  fetchNotificationPreferences: () => mockFetchPrefs(),
  updateNotificationPreferences: (patch: unknown) => mockUpdatePrefs(patch),
}));

vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: { id: "u-pref-1", name: "Ramesh", role: "user", preferredLanguage: "en" },
    location: { coords: { lat: 18.922, lon: 72.8347 }, label: "Mumbai", area: "coastal" },
  }),
}));

describe("H1: Notification & Email Preferences page", () => {
  beforeEach(() => {
    mockFetchPrefs.mockReset();
    mockUpdatePrefs.mockReset();
  });

  it("displays locked Security & Transactional emails and lets user mute Product emails only", async () => {
    const user = userEvent.setup();
    mockFetchPrefs.mockResolvedValueOnce({
      product_emails_enabled: true,
      browser_chat_notifications_enabled: true,
      security_emails_enabled: true,
      transactional_emails_enabled: true,
      security_locked: true,
      transactional_locked: true,
    });
    mockUpdatePrefs.mockResolvedValueOnce({
      product_emails_enabled: false,
      browser_chat_notifications_enabled: true,
      security_emails_enabled: true,
      transactional_emails_enabled: true,
      security_locked: true,
      transactional_locked: true,
    });

    render(
      <MemoryRouter initialEntries={["/settings/notifications"]}>
        <ThemeProvider>
          <I18nProvider>
            <NotificationPreferencesPage />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Email & Notification Preferences/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Always on/i)).toHaveLength(2);

    const productSwitch = screen.getByRole("switch", { name: /Product updates & tips/i });
    expect(productSwitch).toHaveAttribute("aria-checked", "true");

    await user.click(productSwitch);
    await waitFor(() =>
      expect(mockUpdatePrefs).toHaveBeenCalledWith({ product_emails_enabled: false }),
    );
    expect(productSwitch).toHaveAttribute("aria-checked", "false");
    expect(screen.getByRole("status")).toHaveTextContent(/Preferences saved/i);
  });

  it("localizes notification preferences copy across all 11 languages", () => {
    expect(Object.keys(notificationPrefsCopy)).toHaveLength(LANGUAGES.length);
    for (const { code } of LANGUAGES) {
      expect(notificationPrefsCopy[code].pageTitle.length).toBeGreaterThan(0);
      expect(notificationPrefsCopy[code].alwaysOnBadge.length).toBeGreaterThan(0);
      if (code !== "en") {
        expect(notificationPrefsCopy[code].pageTitle).not.toBe(notificationPrefsCopy.en.pageTitle);
      }
    }
  });
});
