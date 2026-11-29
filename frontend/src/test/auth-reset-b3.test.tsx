import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/orca/i18n";
import { ThemeProvider } from "@/lib/orca/theme";

const mocks = vi.hoisted(() => ({
  signIn: vi.fn(),
  register: vi.fn(),
  verifyEmail: vi.fn(),
  signInGoogle: vi.fn(),
  warmUpBackend: vi.fn(),
  requestPasswordReset: vi.fn(),
  confirmPasswordReset: vi.fn(),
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
  requestPasswordReset: mocks.requestPasswordReset,
  confirmPasswordReset: mocks.confirmPasswordReset,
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

describe("AuthPage password reset flow after B1 & B2 (B3)", () => {
  beforeEach(() => {
    mocks.requestPasswordReset.mockReset();
    mocks.confirmPasswordReset.mockReset();
  });

  it("completes forgot-password and reset-password and returns cleanly to email sign-in", async () => {
    mocks.requestPasswordReset.mockResolvedValueOnce({
      status: "ok",
      message: "If a matching account exists, password reset instructions have been sent.",
    });
    mocks.confirmPasswordReset.mockResolvedValueOnce({
      status: "ok",
      message: "Password updated successfully.",
    });

    renderAuth();

    // Even if user switched sign-in to phone first, password reset returns to email sign-in cleanly
    fireEvent.click(screen.getByRole("button", { name: /Sign in with mobile number/i }));
    fireEvent.click(screen.getByRole("button", { name: /Forgot password\?/i }));

    expect(screen.getByRole("heading", { name: /Reset your Matsya password/i })).toBeInTheDocument();

    // Invalid email blocked client-side
    fireEvent.change(screen.getByLabelText(/^Email$/i), { target: { value: "not-an-email" } });
    fireEvent.click(screen.getByRole("button", { name: /Send Reset Code/i }));
    expect(mocks.requestPasswordReset).not.toHaveBeenCalled();

    // Valid email triggers forgot-password request
    fireEvent.change(screen.getByLabelText(/^Email$/i), { target: { value: "captain@example.com" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Send Reset Code/i }));
    });
    expect(mocks.requestPasswordReset).toHaveBeenCalledWith("captain@example.com");

    // Confirm step accepts reset code + new password
    fireEvent.change(screen.getByLabelText(/Reset code/i), { target: { value: "RESET-TOKEN-999" } });
    fireEvent.change(screen.getByLabelText(/New password/i), { target: { value: "NewSecurePass!2026" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Update Password/i }));
    });

    expect(mocks.confirmPasswordReset).toHaveBeenCalledWith("RESET-TOKEN-999", "NewSecurePass!2026");
    expect(screen.getByText(/Password updated\. Please sign in with your new password\./i)).toBeInTheDocument();
    // Returned to email sign-in with email preserved
    expect((screen.getByLabelText(/^Email$/i) as HTMLInputElement).value).toBe("captain@example.com");
  });

  it("shows a helpful notice if email delivery is unconfigured", async () => {
    mocks.requestPasswordReset.mockRejectedValueOnce(
      Object.assign(new Error("PASSWORD_RESET_DELIVERY_UNCONFIGURED"), {
        status: 503,
        code: "PASSWORD_RESET_DELIVERY_UNCONFIGURED",
      }),
    );

    renderAuth();
    fireEvent.click(screen.getByRole("button", { name: /Forgot password\?/i }));
    fireEvent.change(screen.getByLabelText(/^Email$/i), { target: { value: "captain@example.com" } });

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Send Reset Code/i }));
    });

    expect(screen.getByRole("alert")).toHaveTextContent(/not configured on this server yet/i);
  });
});
