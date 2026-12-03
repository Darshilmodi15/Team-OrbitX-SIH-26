import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import FaqPage from "@/pages/FaqPage";
import LandingPage from "@/pages/LandingPage";
import { Footer } from "@/components/Footer";
import { AppShell } from "@/components/orca/AppShell";
import { faqCopy } from "@/lib/orca/faq-copy";
import { I18nProvider, LANGUAGES } from "@/lib/orca/i18n";
import { ThemeProvider } from "@/lib/orca/theme";
import { SUPPORT_EMAIL } from "@/lib/brand";

vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: { id: "u-1", name: "Ramesh", role: "user", preferredLanguage: "en" },
    location: { coords: { lat: 18.922, lon: 72.8347 }, label: "Mumbai", area: "coastal" },
  }),
}));

vi.mock("@/services/api", () => ({
  warmUpBackend: vi.fn(),
}));

describe("F1: FAQ page, translations, and navigation links", () => {
  it("renders all draft FAQ questions and answers with clickable support and emergency links", () => {
    render(
      <MemoryRouter initialEntries={["/faq"]}>
        <ThemeProvider>
          <I18nProvider>
            <FaqPage />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    expect(screen.getByRole("heading", { name: /Frequently Asked Questions/i })).toBeInTheDocument();
    expect(screen.getByText("What is Matsya?")).toBeInTheDocument();
    expect(screen.getByText(/A safety assistant for fishers\./i)).toBeInTheDocument();
    expect(screen.getByText("Is Matsya an official weather warning?")).toBeInTheDocument();
    expect(screen.getByText(/Always follow IMD, INCOIS and the Coast Guard/i)).toBeInTheDocument();
    expect(screen.getByText("Is it free?")).toBeInTheDocument();
    expect(screen.getByText("Yes, for fishers.")).toBeInTheDocument();
    expect(screen.getByText("Which languages does it support?")).toBeInTheDocument();
    expect(screen.getByText(/English and 10 Indian languages, including romanised text\./i)).toBeInTheDocument();
    expect(screen.getByText("Where does the data come from?")).toBeInTheDocument();
    expect(screen.getByText(/INCOIS, Open-Meteo and maritime boundary datasets\./i)).toBeInTheDocument();
    expect(screen.getByText("What happens to my location and SOS?")).toBeInTheDocument();
    expect(screen.getByText(/Matsya does not dispatch rescue itself/i)).toBeInTheDocument();
    expect(screen.getByText("How do I contact support?")).toBeInTheDocument();

    const mailLinks = screen.getAllByRole("link", { name: new RegExp(SUPPORT_EMAIL.replace(".", "\\."), "i") });
    expect(mailLinks.some((a) => a.getAttribute("href") === `mailto:${SUPPORT_EMAIL}`)).toBe(true);
  });

  it("provides localized FAQ content across all 11 supported languages", () => {
    expect(Object.keys(faqCopy)).toHaveLength(LANGUAGES.length);
    for (const { code } of LANGUAGES) {
      const entry = faqCopy[code];
      expect(entry.title.length).toBeGreaterThan(0);
      expect(entry.navLabel.length).toBeGreaterThan(0);
      expect(entry.items.length).toBeGreaterThanOrEqual(7);
      for (const item of entry.items) {
        expect(item.question.trim().length).toBeGreaterThan(0);
        expect(item.answer.trim().length).toBeGreaterThan(0);
      }
      if (code !== "en") {
        expect(entry.title).not.toBe(faqCopy.en.title);
        expect(entry.items[0].question).not.toBe(faqCopy.en.items[0].question);
      }
    }
  });

  it("links /faq from the Footer, AppShell menu, and LandingPage nav/footer", () => {
    const { unmount } = render(
      <MemoryRouter>
        <ThemeProvider>
          <I18nProvider>
            <Footer />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: /^FAQ$/i })).toHaveAttribute("href", "/faq");
    unmount();

    const { unmount: unmountShell } = render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <ThemeProvider>
          <I18nProvider>
            <AppShell>
              <div>Body</div>
            </AppShell>
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole("button", { name: /^Account & menu$/i }));
    const faqLinks = screen.getAllByRole("link", { name: /^FAQ$/i });
    expect(faqLinks.length).toBeGreaterThanOrEqual(2); // Account menu + Footer
    expect(faqLinks.every((link) => link.getAttribute("href") === "/faq")).toBe(true);
    unmountShell();

    render(
      <MemoryRouter>
        <ThemeProvider>
          <I18nProvider>
            <LandingPage />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );
    const landingFaqLinks = screen.getAllByRole("link", { name: /^FAQ$/i });
    expect(landingFaqLinks.length).toBeGreaterThanOrEqual(2); // Landing nav + Landing footer
    expect(landingFaqLinks.every((link) => link.getAttribute("href") === "/faq")).toBe(true);
  });
});
