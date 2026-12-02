import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import {
  BROWSER_CHAT_PREF_KEY,
  BROWSER_CHAT_PROMPTED_KEY,
  notifyChatAnswerReady,
  promptNotificationPermissionAfterFirstChat,
  setBrowserChatNotificationsEnabled,
} from "@/lib/orca/browser-notifications";
import AssistantPage from "@/pages/AssistantPage";
import { I18nProvider } from "@/lib/orca/i18n";
import { ThemeProvider } from "@/lib/orca/theme";

const mockSendChat = vi.fn();

vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: { id: "u-h6", name: "Ramesh", role: "user", preferredLanguage: "en" },
    location: { coords: { lat: 18.922, lon: 72.8347 }, label: "Mumbai", area: "coastal" },
    setLocation: vi.fn(),
  }),
}));

vi.mock("@/lib/orca/snapshot", () => ({
  fetchSnapshot: vi.fn(),
  fetchSnapshotById: vi.fn(),
  snapshotExpired: () => false,
  useMarineSnapshot: () => ({
    snapshot: null,
    loading: false,
    error: null,
    refetch: vi.fn(),
    adopt: vi.fn(),
  }),
}));

vi.mock("@/services/api", () => ({
  sendChatMessage: (...args: unknown[]) => mockSendChat(...args),
  saveSelectedLocation: vi.fn(),
  synthesizeVoiceAudio: vi.fn(),
  fetchConversations: vi.fn().mockResolvedValue([]),
  fetchConversation: vi.fn(),
  createConversation: vi.fn().mockResolvedValue({
    id: "conv-h6",
    title: "Test",
    updated_at: "2026-12-02T12:00:00Z",
  }),
  deleteConversation: vi.fn(),
  fetchNotifications: vi.fn().mockResolvedValue({ unread_count: 0, notifications: [] }),
  fetchNotificationPreferences: vi.fn().mockResolvedValue({
    product_emails_enabled: true,
    browser_chat_notifications_enabled: true,
    security_emails_enabled: true,
    transactional_emails_enabled: true,
    security_locked: true,
    transactional_locked: true,
  }),
}));

interface MockNotificationInstance {
  title: string;
  options?: NotificationOptions;
  onclick: (() => void) | null;
  close: ReturnType<typeof vi.fn>;
}

function installMockNotification(initialPermission: NotificationPermission) {
  const instances: MockNotificationInstance[] = [];
  const requestPermission = vi.fn().mockResolvedValue("granted" as NotificationPermission);

  class FakeNotification {
    static permission: NotificationPermission = initialPermission;
    static requestPermission = requestPermission;
    title: string;
    options?: NotificationOptions;
    onclick: (() => void) | null = null;
    close = vi.fn();

    constructor(title: string, options?: NotificationOptions) {
      this.title = title;
      this.options = options;
      instances.push(this);
    }
  }

  Object.defineProperty(window, "Notification", {
    value: FakeNotification,
    writable: true,
    configurable: true,
  });

  return { instances, requestPermission, FakeNotification };
}

function setDocumentHidden(hidden: boolean) {
  Object.defineProperty(document, "hidden", {
    value: hidden,
    configurable: true,
  });
}

describe("H6: Browser Notification API for hidden-tab slow chat answers", () => {
  const origNotification = window.Notification;

  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("matsya.guided_tour.completed.v1", "1");
    mockSendChat.mockReset();
    setDocumentHidden(false);
  });

  afterEach(() => {
    Object.defineProperty(window, "Notification", {
      value: origNotification,
      writable: true,
      configurable: true,
    });
    vi.restoreAllMocks();
  });

  it("asks Notification permission once after first chat and never nags twice", async () => {
    const { requestPermission } = installMockNotification("default");

    const first = await promptNotificationPermissionAfterFirstChat();
    expect(first).toBe("granted");
    expect(requestPermission).toHaveBeenCalledTimes(1);
    expect(localStorage.getItem(BROWSER_CHAT_PROMPTED_KEY)).toBe("1");

    // Second call skips prompting even if permission remained default
    const second = await promptNotificationPermissionAfterFirstChat();
    expect(second).toBe("skipped");
    expect(requestPermission).toHaveBeenCalledTimes(1);
  });

  it("notifies ONLY when hidden AND elapsed > 5s AND enabled AND granted, and clicking focuses tab", () => {
    const { instances } = installMockNotification("granted");
    const focusSpy = vi.spyOn(window, "focus").mockImplementation(() => {});

    // 1. Tab visible -> no notification
    setDocumentHidden(false);
    expect(notifyChatAnswerReady({ answerPreview: "Wave height 1.2 m", elapsedMs: 6500 })).toBeNull();
    expect(instances).toHaveLength(0);

    // 2. Tab hidden, fast answer (<= 5s) -> no notification
    setDocumentHidden(true);
    expect(notifyChatAnswerReady({ answerPreview: "Wave height 1.2 m", elapsedMs: 4999 })).toBeNull();
    expect(notifyChatAnswerReady({ answerPreview: "Wave height 1.2 m", elapsedMs: 5000 })).toBeNull();
    expect(instances).toHaveLength(0);

    // 3. Tab hidden, slow answer (> 5s), setting OFF -> no notification
    setBrowserChatNotificationsEnabled(false);
    expect(localStorage.getItem(BROWSER_CHAT_PREF_KEY)).toBe("0");
    expect(notifyChatAnswerReady({ answerPreview: "Wave height 1.2 m", elapsedMs: 7000 })).toBeNull();
    expect(instances).toHaveLength(0);

    // 4. Tab hidden, slow answer (> 5s), setting ON -> fires notification & click focuses window!
    setBrowserChatNotificationsEnabled(true);
    const notif = notifyChatAnswerReady({
      answerPreview: "Sea state near Mumbai is moderate at 1.5 m.",
      elapsedMs: 5200,
      title: "Matsya — Answer ready",
    });
    expect(notif).not.toBeNull();
    expect(instances).toHaveLength(1);
    expect(instances[0]!.title).toBe("Matsya — Answer ready");
    expect(instances[0]!.options?.body).toContain("Sea state near Mumbai");

    instances[0]!.onclick?.();
    expect(focusSpy).toHaveBeenCalledTimes(1);
    expect(instances[0]!.close).toHaveBeenCalledTimes(1);
  });

  it("integrates with AssistantPage: prompts after first chat and notifies on >5s hidden reply", async () => {
    const user = userEvent.setup();
    const { instances, requestPermission, FakeNotification } = installMockNotification("default");
    const focusSpy = vi.spyOn(window, "focus").mockImplementation(() => {});

    let now = 1_700_000_000_000;
    vi.spyOn(Date, "now").mockImplementation(() => now);

    // First chat (fast, visible) -> asks permission after first chat
    mockSendChat.mockImplementationOnce(async () => {
      now += 1500;
      return {
        answer: "Conditions are calm near Mumbai.",
        language: "en",
        language_name: "English",
        sources_used: [],
        reasoning: [],
      };
    });

    // Second chat (slow 6.2s, tab hidden, permission now granted) -> fires Notification!
    mockSendChat.mockImplementationOnce(async () => {
      FakeNotification.permission = "granted";
      setDocumentHidden(true);
      now += 6200;
      return {
        answer: "Detailed 48-hour forecast: waves rising to 2.1 m tomorrow.",
        language: "en",
        language_name: "English",
        sources_used: [],
        reasoning: [],
      };
    });

    render(
      <MemoryRouter initialEntries={["/assistant"]}>
        <ThemeProvider>
          <I18nProvider>
            <Routes>
              <Route path="/assistant" element={<AssistantPage />} />
              <Route path="/assistant/c/:conversationId" element={<AssistantPage />} />
            </Routes>
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    const textarea = await screen.findByRole("textbox", { name: /ask/i });
    await user.type(textarea, "Is sea calm?{Enter}");
    await screen.findByText(/Conditions are calm near Mumbai/i);
    expect(requestPermission).toHaveBeenCalledTimes(1);
    expect(instances).toHaveLength(0);

    await user.type(textarea, "Give full 48h forecast{Enter}");
    await screen.findByText(/Detailed 48-hour forecast/i);
    expect(instances).toHaveLength(1);
    expect(instances[0]!.options?.body).toContain("Detailed 48-hour forecast");

    instances[0]!.onclick?.();
    expect(focusSpy).toHaveBeenCalledTimes(1);
  });
});
