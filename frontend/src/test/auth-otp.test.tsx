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
  resendVerificationOtp: vi.fn(),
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
  resendVerificationOtp: mocks.resendVerificationOtp,
}));

vi.mock("@/components/SEO", () => ({ SEO: () => null }));

import AuthPage from "@/pages/AuthPage";

function renderAuth() {
  return render(
    <MemoryRouter initialEntries={["/login"]}>
      <ThemeProvider>
        <I18nProvider>
          <AuthPage />
        </I18nProvider>
      </ThemeProvider>
    </MemoryRouter>,
  );
}

describe("AuthPage email OTP verification flow (B1)", () => {
  beforeEach(() => {
    mocks.signIn.mockReset();
    mocks.register.mockReset();
    mocks.verifyEmail.mockReset();
    mocks.resendVerificationOtp.mockReset();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("opens the 6-digit OTP verification step after signup with 60s resend cooldown", async () => {
    vi.useFakeTimers();
    mocks.register.mockResolvedValueOnce({
      verificationRequired: true,
      email: "captain@example.com",
      resendCooldownSeconds: 60,
      message: "We sent a 6-digit verification code to your email.",
    });
    mocks.verifyEmail.mockResolvedValueOnce({
      id: "u1",
      name: "Captain Patel",
      contact: "captain@example.com",
      email: "captain@example.com",
      emailVerified: true,
      phoneVerified: false,
      role: "user",
    });
    mocks.resendVerificationOtp.mockResolvedValueOnce({
      status: "ok",
      resend_cooldown_seconds: 60,
      message: "A new 6-digit code has been sent.",
    });

    renderAuth();

    // Switch to register mode
    const registerTab = screen.getAllByRole("button", { name: /^Create account$/i })[0];
    fireEvent.click(registerTab);

    fireEvent.change(screen.getByLabelText(/Full name/i), { target: { value: "Captain Patel" } });
    fireEvent.change(screen.getByLabelText(/^Email$/i), {
      target: { value: "captain@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/^Mobile number$/i), {
      target: { value: "+91 98765 43210" },
    });
    fireEvent.change(screen.getByLabelText(/^Password$/i), { target: { value: "StrongPass123" } });
    fireEvent.change(screen.getByLabelText(/Confirm password/i), {
      target: { value: "StrongPass123" },
    });

    const submitBtn = screen
      .getAllByRole("button", { name: /^Create account$/i })
      .find((el) => el.getAttribute("type") === "submit")!;
    await act(async () => {
      fireEvent.click(submitBtn);
    });

    expect(screen.getByRole("heading", { name: /Verify your email/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Resend code in 60s/i })).toBeDisabled();

    // Advance 60 seconds -> resend button becomes enabled
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    const resendBtn = screen.getByRole("button", { name: /^Resend code$/i });
    expect(resendBtn).toBeEnabled();

    await act(async () => {
      fireEvent.click(resendBtn);
    });
    expect(mocks.resendVerificationOtp).toHaveBeenCalledWith("captain@example.com");
    expect(screen.getByRole("button", { name: /Resend code in 60s/i })).toBeDisabled();

    // Enter 6-digit code and verify
    fireEvent.change(screen.getByLabelText(/6-digit verification code/i), {
      target: { value: "482913" },
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /^Verify email$/i }));
    });
    expect(mocks.verifyEmail).toHaveBeenCalledWith({
      email: "captain@example.com",
      code: "482913",
      remember: true,
    });
  });

  it("redirects existing unverified users to OTP verification on login", async () => {
    mocks.signIn.mockRejectedValueOnce(
      Object.assign(new Error("Please verify your email address."), {
        status: 403,
        code: "EMAIL_VERIFICATION_REQUIRED",
        email: "legacy@example.com",
        resendCooldownSeconds: 45,
      }),
    );

    renderAuth();

    fireEvent.change(screen.getByLabelText(/^Email$/i), {
      target: { value: "legacy@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/^Password$/i), { target: { value: "LegacyPass123" } });

    const submitBtn = screen
      .getAllByRole("button", { name: /^Sign in$/i })
      .find((el) => el.getAttribute("type") === "submit")!;
    await act(async () => {
      fireEvent.click(submitBtn);
    });

    expect(screen.getByRole("heading", { name: /Verify your email/i })).toBeInTheDocument();
    expect(screen.getByText(/legacy@example\.com/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Resend code in 45s/i })).toBeDisabled();
  });
});
