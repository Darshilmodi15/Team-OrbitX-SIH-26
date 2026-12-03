import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { FeedbackModal } from "@/components/orca/FeedbackModal";
import { AppShell } from "@/components/orca/AppShell";
import { feedbackCopy } from "@/lib/orca/feedback-copy";
import { I18nProvider, LANGUAGES } from "@/lib/orca/i18n";
import { ThemeProvider } from "@/lib/orca/theme";

const mockSubmitFeedback = vi.fn();

vi.mock("@/services/api", () => ({
  submitFeedback: (...args: unknown[]) => mockSubmitFeedback(...args),
}));

vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: {
      id: "u-fb-1",
      name: "Captain Ramesh",
      email: "ramesh@matsya.app",
      role: "user",
      preferredLanguage: "en",
    },
    location: { coords: { lat: 18.922, lon: 72.8347 }, label: "Mumbai", area: "coastal" },
  }),
}));

describe("F2: Feedback button and modal", () => {
  beforeEach(() => {
    mockSubmitFeedback.mockReset();
    localStorage.removeItem("matsya.guided_tour.completed.v1");
  });

  it("opens from the AppShell Feedback button, validates inputs, and submits rating, message, and optional contact", async () => {
    const user = userEvent.setup();
    mockSubmitFeedback.mockResolvedValueOnce({
      id: "fb-123",
      rating: 5,
      email_delivery_status: "sent",
      created_at: "2026-12-02T12:00:00Z",
      message: "Thank you for your feedback.",
    });

    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <ThemeProvider>
          <I18nProvider>
            <AppShell>
              <div>Dashboard body</div>
            </AppShell>
            <FeedbackModal />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    // Footer feedback button is directly visible; header feedback lives inside Account & menu popover
    const accountTrigger = screen.getByRole("button", { name: /^Account & menu$/i });
    await user.click(accountTrigger);

    const feedbackButtons = screen.getAllByRole("button", { name: /^Feedback$/i });
    expect(feedbackButtons.length).toBeGreaterThanOrEqual(2); // Account menu + Footer
    await user.click(feedbackButtons[0]);

    expect(screen.getByRole("dialog", { name: /Send feedback/i })).toBeInTheDocument();

    // Contact pre-fills from signed-in user email and remains editable
    const contactInput = screen.getByLabelText(/Contact \(optional\)/i) as HTMLInputElement;
    expect(contactInput.value).toBe("ramesh@matsya.app");

    // Validation blocks empty submit
    await user.click(screen.getByRole("button", { name: /^Send feedback$/i }));
    expect(screen.getByRole("alert")).toHaveTextContent(/Please select a rating/i);
    expect(mockSubmitFeedback).not.toHaveBeenCalled();

    // Fill rating, message, and custom optional contact
    await user.click(screen.getByRole("radio", { name: /5 — Excellent/i }));
    await user.type(screen.getByLabelText(/Your message/i), "Wave map is super helpful before departure.");
    await user.clear(contactInput);
    await user.type(contactInput, "custom@example.com");
    await user.click(screen.getByRole("button", { name: /^Send feedback$/i }));

    await waitFor(() => expect(mockSubmitFeedback).toHaveBeenCalledTimes(1));
    expect(mockSubmitFeedback).toHaveBeenCalledWith(
      expect.objectContaining({
        rating: 5,
        message: "Wave map is super helpful before departure.",
        contact: "custom@example.com",
        language: "en",
      }),
    );

    expect(await screen.findByText(/Thank you for your feedback/i)).toBeInTheDocument();
  });

  it("provides localized feedback UI copy across all 11 supported languages", () => {
    expect(Object.keys(feedbackCopy)).toHaveLength(LANGUAGES.length);
    for (const { code } of LANGUAGES) {
      const c = feedbackCopy[code];
      expect(c.buttonLabel.length).toBeGreaterThan(0);
      expect(c.title.length).toBeGreaterThan(0);
      expect(c.ratingNames).toHaveLength(5);
      if (code !== "en") {
        expect(c.title).not.toBe(feedbackCopy.en.title);
      }
    }
  });
});
