import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { NotificationBell } from "@/components/orca/NotificationBell";
import { I18nProvider } from "@/lib/orca/i18n";
import { ThemeProvider } from "@/lib/orca/theme";

const mockFetchNotifications = vi.fn();
const mockMarkRead = vi.fn();
const mockMarkAllRead = vi.fn();

vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: { id: "u-h5", name: "Ramesh", role: "user", preferredLanguage: "en" },
  }),
}));

vi.mock("@/services/api", () => ({
  fetchNotifications: (...args: unknown[]) => mockFetchNotifications(...args),
  markNotificationAsRead: (...args: unknown[]) => mockMarkRead(...args),
  markAllNotificationsAsRead: (...args: unknown[]) => mockMarkAllRead(...args),
}));

const SAMPLE_ITEMS = [
  {
    id: "n-sos-1",
    user_id: "u-h5",
    title: "SOS desk responding (SOS-1234ABCD)",
    message: "Your SOS status changed to RESPONDING (MRCC Mumbai).",
    severity: "HIGH",
    category: "SOS",
    source: "Matsya SOS Desk",
    timestamp: "2026-12-02T10:00:00Z",
    is_read: false,
    action_link: "/services",
  },
  {
    id: "n-alert-1",
    user_id: "u-h5",
    title: "Severe Sea Condition Alert",
    message: "Wave height 3.1 m expected near Veraval.",
    severity: "CRITICAL",
    category: "WEATHER",
    source: "Matsya Safety Engine",
    timestamp: "2026-12-02T09:30:00Z",
    is_read: false,
    action_link: "/alerts",
  },
  {
    id: "n-sys-1",
    user_id: "global",
    title: "System maintenance completed",
    message: "Satellite marine bulletins are live.",
    severity: "INFO",
    category: "SYSTEM",
    source: "Matsya System",
    timestamp: "2026-12-02T08:00:00Z",
    is_read: false,
    action_link: null,
  },
];

describe("H5: In-app NotificationBell centre", () => {
  beforeEach(() => {
    mockFetchNotifications.mockReset();
    mockMarkRead.mockReset();
    mockMarkAllRead.mockReset();
    mockFetchNotifications.mockResolvedValue({
      unread_count: 3,
      notifications: SAMPLE_ITEMS.map((item) => ({ ...item })),
    });
    mockMarkRead.mockResolvedValue({ ...SAMPLE_ITEMS[0], is_read: true });
    mockMarkAllRead.mockResolvedValue({ status: "ok", marked_read_count: 2 });
  });

  it("shows unread badge, filters categories, marks single item read, and marks all read", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <ThemeProvider>
          <I18nProvider>
            <NotificationBell />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    const badge = await screen.findByTestId("notification-bell-badge");
    expect(badge).toHaveTextContent("3");

    await user.click(screen.getByTestId("notification-bell-trigger"));
    const panel = await screen.findByTestId("notification-bell-panel");
    expect(within(panel).getByText(/SOS desk responding/i)).toBeInTheDocument();
    expect(within(panel).getByText(/Severe Sea Condition Alert/i)).toBeInTheDocument();
    expect(within(panel).getByText(/System maintenance completed/i)).toBeInTheDocument();

    // Filter to SOS only
    await user.click(within(panel).getByRole("tab", { name: /^SOS$/i }));
    expect(within(panel).getAllByTestId("notification-item")).toHaveLength(1);

    // Return to All and mark first item read
    await user.click(within(panel).getByRole("tab", { name: /^All$/i }));
    const markButtons = within(panel).getAllByTestId("notification-mark-read");
    await user.click(markButtons[0]!);
    expect(mockMarkRead).toHaveBeenCalledWith("n-sos-1");
    await waitFor(() => {
      expect(screen.getByTestId("notification-bell-badge")).toHaveTextContent("2");
    });

    // Mark all read clears badge
    await user.click(within(panel).getByTestId("notification-mark-all-read"));
    expect(mockMarkAllRead).toHaveBeenCalledTimes(1);
    await waitFor(() => {
      expect(screen.queryByTestId("notification-bell-badge")).not.toBeInTheDocument();
    });
  });
});
