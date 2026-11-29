import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/orca/i18n";
import { ThemeProvider } from "@/lib/orca/theme";

const mocks = vi.hoisted(() => ({
  signIn: vi.fn(),
  register: vi.fn(),
  verifyEmail: vi.fn(),
  signInGoogle: vi.fn(),
  warmUpBackend: vi.fn(),
}));

vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    signIn: mocks.signIn,
    register: mocks.register,
    verifyEmail: mocks.verifyEmail,
    signInGoogle: mocks.signInGoogle,
  }),
}));

vi.mock("@/services/api", async (orig) => ({
  ...(await orig<any>()),
  warmUpBackend: mocks.warmUpBackend,
}));

vi.mock("@/components/SEO", () => ({ SEO: () => null }));

import AuthPage from "@/pages/AuthPage";

describe("AuthPage server warm-up and staged progress (A2)", () => {
  beforeEach(() => {
    mocks.signIn.mockReset();
    mocks.register.mockReset();
    mocks.warmUpBackend.mockReset();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("pings /health warm-up on mount and shows staged wake-up progress on slow auth", async () => {
    vi.useFakeTimers();
    let resolveLogin!: () => void;
    mocks.signIn.mockReturnValueOnce(new Promise<void>((res) => { resolveLogin = res; }));

    render(
      <MemoryRouter initialEntries={["/login"]}>
        <ThemeProvider>
          <I18nProvider>
            <AuthPage />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    expect(mocks.warmUpBackend).toHaveBeenCalledTimes(1);

    fireEvent.change(screen.getByLabelText(/Mobile number \/ Email/i), {
      target: { value: "fisher@matsya.app" },
    });
    fireEvent.change(screen.getByLabelText(/^Password$/i), {
      target: { value: "secret123" },
    });
    const submitBtn = screen
      .getAllByRole("button", { name: /^Sign in$/i })
      .find((el) => el.getAttribute("type") === "submit")!;
    fireEvent.click(submitBtn);

    expect(screen.getByRole("button", { name: /Signing in/i })).toBeDisabled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2600);
    });
    expect(screen.getByRole("button", { name: /Waking up server/i })).toBeDisabled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(5600);
    });
    expect(screen.getByRole("button", { name: /Server is starting up/i })).toBeDisabled();

    await act(async () => {
      resolveLogin();
    });
  });
});
