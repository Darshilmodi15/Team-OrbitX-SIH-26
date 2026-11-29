import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/orca/i18n";
import { ThemeProvider } from "@/lib/orca/theme";
import { normalizePhoneNumber } from "@/lib/orca/phone";
import { IncidentCard } from "@/components/orca/IncidentCard";

const mocks = vi.hoisted(() => ({
  signIn: vi.fn(),
  register: vi.fn(),
  verifyEmail: vi.fn(),
  signInGoogle: vi.fn(),
  signOut: vi.fn(),
  setVesselClass: vi.fn(),
  warmUpBackend: vi.fn(),
}));

vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: {
      id: "u-b2",
      name: "Captain Veraval",
      email: "veraval@example.com",
      mobileNumber: "+919825011223",
      emailVerified: true,
      phoneVerified: false,
      contact: "veraval@example.com",
      role: "user",
    },
    location: null,
    signIn: mocks.signIn,
    register: mocks.register,
    verifyEmail: mocks.verifyEmail,
    signInGoogle: mocks.signInGoogle,
    signOut: mocks.signOut,
    setVesselClass: mocks.setVesselClass,
  }),
}));

vi.mock("@/services/api", async (orig) => ({
  ...(await orig<any>()),
  warmUpBackend: mocks.warmUpBackend,
  fetchActiveSessions: vi.fn().mockResolvedValue([]),
  fetchPushConfig: vi.fn().mockResolvedValue({ configured: false, vapid_public_key: null }),
}));

vi.mock("@/components/SEO", () => ({ SEO: () => null }));

import AuthPage from "@/pages/AuthPage";
import SettingsPage from "@/pages/SettingsPage";

describe("Split email & phone fields and unverified badges (B2)", () => {
  beforeEach(() => {
    mocks.signIn.mockReset();
    mocks.register.mockReset();
  });

  it("normalizes Indian (+91) and international E.164 phone numbers and rejects invalid ones", () => {
    expect(normalizePhoneNumber("9876543210")).toBe("+919876543210");
    expect(normalizePhoneNumber("+91 98765 43210")).toBe("+919876543210");
    expect(normalizePhoneNumber("+44 7911 123456")).toBe("+447911123456");
    expect(normalizePhoneNumber("12345")).toBeNull();
    expect(normalizePhoneNumber("+911234567890")).toBeNull();
  });

  it("renders separate Email and required Mobile number inputs with SOS consent text on signup", async () => {
    mocks.register.mockResolvedValueOnce({
      verificationRequired: true,
      email: "fisher@example.com",
      resendCooldownSeconds: 60,
      message: "OTP sent",
    });

    render(
      <MemoryRouter initialEntries={["/login"]}>
        <ThemeProvider>
          <I18nProvider>
            <AuthPage />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    const registerTab = screen.getAllByRole("button", { name: /^Create account$/i })[0];
    fireEvent.click(registerTab);

    // No combined "Mobile number / Email" input
    expect(screen.queryByLabelText(/Mobile number \/ Email/i)).toBeNull();
    expect(screen.getByLabelText(/^Email$/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/^Mobile number$/i)).toBeInTheDocument();
    expect(screen.getByText(/shared with maritime authorities only if you record an SOS/i)).toBeInTheDocument();

    // Missing phone fails client-side validation
    fireEvent.change(screen.getByLabelText(/Full name/i), { target: { value: "Captain Dev" } });
    fireEvent.change(screen.getByLabelText(/^Email$/i), { target: { value: "fisher@example.com" } });
    fireEvent.change(screen.getByLabelText(/^Password$/i), { target: { value: "StrongPass123" } });
    fireEvent.change(screen.getByLabelText(/Confirm password/i), { target: { value: "StrongPass123" } });

    const submitBtn = screen
      .getAllByRole("button", { name: /^Create account$/i })
      .find((el) => el.getAttribute("type") === "submit")!;
    fireEvent.click(submitBtn);
    expect(screen.getByText(/Mobile number is required/i)).toBeInTheDocument();
    expect(mocks.register).not.toHaveBeenCalled();

    // Valid formatted phone passes normalized E.164 to register()
    fireEvent.change(screen.getByLabelText(/^Mobile number$/i), {
      target: { value: "+91 98250 11223" },
    });
    await act(async () => {
      fireEvent.click(submitBtn);
    });
    expect(mocks.register).toHaveBeenCalledWith(
      expect.objectContaining({
        email: "fisher@example.com",
        mobileNumber: "+919825011223",
      }),
    );
  });

  it("displays 'Not verified' badge wherever a user phone number is shown", async () => {
    render(
      <MemoryRouter initialEntries={["/settings"]}>
        <ThemeProvider>
          <I18nProvider>
            <SettingsPage />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    expect(screen.getByText("+919825011223")).toBeInTheDocument();
    expect(screen.getByText("Not verified")).toBeInTheDocument();
    expect(screen.getByText("Verified")).toBeInTheDocument();

    render(
      <MemoryRouter>
        <ThemeProvider>
          <I18nProvider>
            <IncidentCard
              incident={{
                sos_id: "SOS-B2-1",
                status: "RECEIVED",
                recorded_telemetry: {
                  lat: 20.9,
                  lon: 70.37,
                  contact_phone: "+919825011223",
                },
              }}
            />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );
    expect(screen.getAllByText("Not verified").length).toBeGreaterThanOrEqual(2);
  });
});
