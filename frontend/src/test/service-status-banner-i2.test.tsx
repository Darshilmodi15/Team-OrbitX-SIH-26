import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import AuthPage from "@/pages/AuthPage";
import { I18nProvider, LANGUAGES } from "@/lib/orca/i18n";
import { statusBannerCopy } from "@/lib/orca/status-banner-copy";
import { ThemeProvider } from "@/lib/orca/theme";
import { resetBackendHealthCache } from "@/services/api";

const mocks = vi.hoisted(() => ({
  signIn: vi.fn(),
  register: vi.fn(),
  verifyEmail: vi.fn(),
  signInGoogle: vi.fn(),
}));

vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    signIn: mocks.signIn,
    register: mocks.register,
    verifyEmail: mocks.verifyEmail,
    signInGoogle: mocks.signInGoogle,
  }),
}));

vi.mock("@/components/SEO", () => ({ SEO: () => null }));

describe("I2: Frontend health status banner on AuthPage", () => {
  beforeEach(() => {
    localStorage.clear();
    resetBackendHealthCache();
    mocks.signIn.mockReset();
    mocks.register.mockReset();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    resetBackendHealthCache();
  });

  it("shows exact outage message when /health returns 503 and clears after Retry succeeds", async () => {
    const user = userEvent.setup();
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: false,
        status: 503,
        json: async () => ({ status: "unhealthy", login_available: false }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({ status: "healthy", login_available: true }),
      });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter initialEntries={["/login"]}>
        <ThemeProvider>
          <I18nProvider>
            <AuthPage />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    const banner = await screen.findByTestId("service-status-banner");
    expect(banner).toHaveTextContent(
      "Login is temporarily unavailable. We are fixing it.",
    );

    await user.click(screen.getByRole("button", { name: /Check again/i }));
    await waitFor(() => {
      expect(screen.queryByTestId("service-status-banner")).not.toBeInTheDocument();
    });
  });

  it("shows localized message in Hindi when selected language is Hindi and /health fails with network error", async () => {
    localStorage.setItem("orca.lang", "hi");
    vi.stubGlobal("fetch", vi.fn().mockRejectedValueOnce(new Error("Network down")));

    render(
      <MemoryRouter initialEntries={["/login"]}>
        <ThemeProvider>
          <I18nProvider>
            <AuthPage />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    const banner = await screen.findByTestId("service-status-banner");
    expect(banner).toHaveTextContent(statusBannerCopy.hi.loginUnavailable);
  });

  it("replaces raw ACCOUNT_STORAGE_UNAVAILABLE errors with friendly outage banner", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({ status: "healthy", login_available: true }),
      }),
    );
    mocks.signIn.mockRejectedValueOnce(new Error("ACCOUNT_STORAGE_UNAVAILABLE"));
    const user = userEvent.setup();

    render(
      <MemoryRouter initialEntries={["/login"]}>
        <ThemeProvider>
          <I18nProvider>
            <AuthPage />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    await user.type(screen.getByLabelText(/^Email$/i), "fisher@matsya.app");
    await user.type(screen.getByLabelText(/^Password$/i), "secret123");
    const signInButtons = screen.getAllByRole("button", { name: /^Sign in$/i });
    await user.click(signInButtons[signInButtons.length - 1]!);

    const banner = await screen.findByTestId("service-status-banner");
    expect(banner).toHaveTextContent("Login is temporarily unavailable. We are fixing it.");
    expect(screen.queryByText(/ACCOUNT_STORAGE_UNAVAILABLE/)).not.toBeInTheDocument();
  });

  it("provides translated status banner copy across all 11 supported languages", () => {
    expect(Object.keys(statusBannerCopy)).toHaveLength(LANGUAGES.length);
    for (const { code } of LANGUAGES) {
      expect(statusBannerCopy[code].loginUnavailable.length).toBeGreaterThan(10);
      expect(statusBannerCopy[code].checkAgain.length).toBeGreaterThan(2);
      if (code !== "en") {
        expect(statusBannerCopy[code].loginUnavailable).not.toBe(
          statusBannerCopy.en.loginUnavailable,
        );
      }
    }
  });
});
