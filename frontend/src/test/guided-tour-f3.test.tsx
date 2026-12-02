import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppShell } from "@/components/orca/AppShell";
import SettingsPage from "@/pages/SettingsPage";
import { I18nProvider, LANGUAGES } from "@/lib/orca/i18n";
import { ThemeProvider } from "@/lib/orca/theme";
import {
  clearTourCompletion,
  getTourCopy,
  isTourCompleted,
  markTourCompleted,
  tourCopy,
} from "@/lib/orca/tour-copy";

const { driveMock, destroyMock, driverFactoryMock } = vi.hoisted(() => ({
  driveMock: vi.fn(),
  destroyMock: vi.fn(),
  driverFactoryMock: vi.fn(),
}));

vi.mock("driver.js", () => ({
  driver: (...args: unknown[]) => driverFactoryMock(...args),
}));

vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: {
      id: "u-tour-1",
      name: "Captain Ramesh",
      email: "ramesh@matsya.app",
      role: "user",
      preferredLanguage: "en",
      vesselClass: "standard",
      emailVerified: true,
    },
    location: { coords: { lat: 18.922, lon: 72.8347 }, label: "Mumbai", area: "coastal" },
    signOut: vi.fn().mockResolvedValue(undefined),
    setVesselClass: vi.fn().mockResolvedValue(undefined),
  }),
}));

vi.mock("@/services/api", () => ({
  fetchActiveSessions: vi.fn().mockResolvedValue([]),
  fetchPushConfig: vi.fn().mockResolvedValue({ configured: false, vapid_public_key: null }),
  revokeSessionById: vi.fn(),
  subscribeWebPush: vi.fn(),
  unsubscribeWebPush: vi.fn(),
}));

describe("F3: First-visit guided walkthrough with driver.js", () => {
  let active = false;
  let lastConfig: Record<string, unknown> | null = null;

  beforeEach(() => {
    vi.useFakeTimers();
    localStorage.clear();
    sessionStorage.clear();
    active = false;
    lastConfig = null;
    driveMock.mockReset();
    destroyMock.mockReset();
    driverFactoryMock.mockReset();

    const instance = {
      isActive: () => active,
      drive: (...args: unknown[]) => {
        active = true;
        driveMock(...args);
      },
      destroy: () => {
        active = false;
        destroyMock();
        const onDestroyed = lastConfig?.onDestroyed as
          | ((el: unknown, step: unknown, opts: { reason: string }) => void)
          | undefined;
        onDestroyed?.(undefined, {}, { reason: "close" });
      },
    };
    driverFactoryMock.mockImplementation((cfg: Record<string, unknown>) => {
      lastConfig = cfg;
      return instance;
    });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("auto-starts on first visit to /dashboard, includes Skip and Next controls, and remembers completion", () => {
    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <ThemeProvider>
          <I18nProvider>
            <AppShell>
              <div>Dashboard content</div>
            </AppShell>
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    expect(driverFactoryMock).not.toHaveBeenCalled();
    act(() => {
      vi.advanceTimersByTime(450);
    });

    expect(driverFactoryMock).toHaveBeenCalledTimes(1);
    expect(driveMock).toHaveBeenCalledWith(0);
    expect(lastConfig).not.toBeNull();
    expect(lastConfig?.nextBtnText).toBe("Next");
    expect(lastConfig?.doneBtnText).toBe("Done");
    expect(lastConfig?.overlayOpacity).toBeGreaterThan(0.5);
    const steps = lastConfig?.steps as Array<{ element: HTMLElement; popover: { title: string } }>;
    expect(steps.length).toBeGreaterThanOrEqual(8);

    // Simulate onPopoverRender injecting the Skip button and clicking Skip
    const footerButtons = document.createElement("div");
    const onPopoverRender = lastConfig?.onPopoverRender as (
      popover: { footerButtons: HTMLElement },
      opts: { driver: { destroy: () => void } },
    ) => void;
    onPopoverRender({ footerButtons }, { driver: driverFactoryMock.mock.results[0].value });
    const skipBtn = footerButtons.querySelector<HTMLButtonElement>("[data-tour-skip]");
    expect(skipBtn).not.toBeNull();
    expect(skipBtn?.textContent).toBe("Skip");

    skipBtn!.click();
    expect(destroyMock).toHaveBeenCalledTimes(1);
    expect(isTourCompleted()).toBe(true);
  });

  it("does not auto-start once completion is stored in localStorage", () => {
    markTourCompleted();

    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <ThemeProvider>
          <I18nProvider>
            <AppShell>
              <div>Dashboard content</div>
            </AppShell>
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(driverFactoryMock).not.toHaveBeenCalled();
  });

  it("replays the tour when clicking 'Replay tour' in Settings", async () => {
    vi.useRealTimers();
    const user = userEvent.setup();
    markTourCompleted();

    render(
      <MemoryRouter initialEntries={["/settings"]}>
        <ThemeProvider>
          <I18nProvider>
            <Routes>
              <Route path="/settings" element={<SettingsPage />} />
              <Route
                path="/dashboard"
                element={
                  <AppShell>
                    <div>Dashboard target</div>
                  </AppShell>
                }
              />
            </Routes>
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    const replayBtn = screen.getByRole("button", { name: /Replay tour/i });
    await user.click(replayBtn);

    expect(isTourCompleted()).toBe(false);
    expect(await screen.findByText("Dashboard target")).toBeInTheDocument();

    await new Promise((resolve) => setTimeout(resolve, 250));
    expect(driverFactoryMock).toHaveBeenCalledTimes(1);
    clearTourCompletion();
  });

  it("translates tour cards and controls across all 11 supported languages", () => {
    expect(Object.keys(tourCopy)).toHaveLength(LANGUAGES.length);
    for (const { code } of LANGUAGES) {
      const c = getTourCopy(code);
      expect(c.next.length).toBeGreaterThan(0);
      expect(c.skip.length).toBeGreaterThan(0);
      expect(c.done.length).toBeGreaterThan(0);
      expect(c.replayButton.length).toBeGreaterThan(0);
      expect(Object.keys(c.steps)).toHaveLength(10);
      if (code !== "en") {
        expect(c.replayButton).not.toBe(tourCopy.en.replayButton);
        expect(c.skip).not.toBe(tourCopy.en.skip);
      }
    }
  });
});
