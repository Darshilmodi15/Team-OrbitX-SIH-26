import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { PolicyPage } from "@/components/orca/PolicyPage";
import { policyCopy } from "@/lib/orca/policy-copy";
import { I18nProvider, LANGUAGES } from "@/lib/orca/i18n";
import { ThemeProvider } from "@/lib/orca/theme";
import { SUPPORT_EMAIL } from "@/lib/brand";

describe("F4: Updated Terms, Privacy Policy, DPDP Act 2023 disclosures, and disclaimers", () => {
  it("includes a top-of-file legal review notice in policy-copy.ts", () => {
    const filePath = resolve(__dirname, "../lib/orca/policy-copy.ts");
    const raw = readFileSync(filePath, "utf8");
    const header = raw.slice(0, 700);
    expect(header).toMatch(/NEEDS LEGAL REVIEW/i);
    expect(header).toMatch(/DPDP/i);
  });

  it("covers all required Privacy Policy disclosures in English", () => {
    const text = policyCopy.en.privacy.join("\n");
    // Brands
    expect(text).toContain("Matsya");
    expect(text).toContain("Sagar Mitra");
    expect(text).toContain("ORCA");
    // Data collected
    expect(text).toMatch(/email/i);
    expect(text).toMatch(/phone/i);
    expect(text).toMatch(/location/i);
    expect(text).toMatch(/SOS records/i);
    expect(text).toMatch(/chat messages/i);
    // Purposes, founder feedback email & retention
    expect(text).toMatch(/Purposes/i);
    expect(text).toMatch(/founder email/i);
    expect(text).toMatch(/Retention/i);
    // Sharing: authorities during SOS + all 5 named service providers
    expect(text).toMatch(/authorities/i);
    expect(text).toContain("Vercel");
    expect(text).toContain("Render");
    expect(text).toContain("Cloudflare");
    expect(text).toContain("Resend");
    expect(text).toContain("Google Gemini");
    // DPDP Act 2023 & grievance contact
    expect(text).toMatch(/DPDP/i);
    expect(text).toContain("2023");
    expect(text).toMatch(/Grievance/i);
    expect(text).toContain(SUPPORT_EMAIL);
    // H8: Security/service emails, IP/device login alert details, and mute rules
    expect(text).toMatch(/security and service emails/i);
    expect(text).toMatch(/IP address/i);
    expect(text).toMatch(/device/i);
    expect(text).toMatch(/login alerts/i);
    expect(text).toMatch(/mute optional product emails/i);
    expect(text).toMatch(/cannot mute security emails or SOS/i);
  });

  it("covers all required Terms of Service and disclaimer items in English", () => {
    const text = policyCopy.en.terms.join("\n");
    expect(text).toContain("Matsya");
    expect(text).toContain("Sagar Mitra");
    expect(text).toContain("ORCA");
    expect(text).toMatch(/NOT an official weather warning service/i);
    expect(text).toMatch(/Limitation of Liability/i);
    expect(text).toMatch(/112/);
    expect(text).toMatch(/1554/);
    expect(text).toMatch(/Simulation mode/i);
    expect(text).toContain(SUPPORT_EMAIL);
  });

  it("provides translated policies, DPDP notice, service providers, and draft notice in all 11 languages", () => {
    expect(Object.keys(policyCopy)).toHaveLength(LANGUAGES.length);
    for (const { code } of LANGUAGES) {
      const entry = policyCopy[code];
      expect(entry.draftNotice.length).toBeGreaterThan(20);
      expect(entry.lastUpdated.length).toBeGreaterThan(5);
      expect(entry.privacy).toHaveLength(7);
      expect(entry.terms).toHaveLength(5);
      const privacyJoined = entry.privacy.join(" ");
      expect(privacyJoined).toContain("Vercel");
      expect(privacyJoined).toContain("Render");
      expect(privacyJoined).toContain("Cloudflare");
      expect(privacyJoined).toContain("Resend");
      expect(privacyJoined).toContain("Google Gemini");
      expect(privacyJoined).toMatch(/DPDP/i);
      expect(privacyJoined).toContain("IP");
      expect(privacyJoined).toMatch(/product/i);
      expect(privacyJoined).toContain("SOS");
      expect(privacyJoined).toContain(SUPPORT_EMAIL);
      if (code !== "en") {
        expect(entry.draftNotice).not.toBe(policyCopy.en.draftNotice);
        expect(entry.terms[0]).not.toBe(policyCopy.en.terms[0]);
      }
    }
  });

  it("renders PolicyPage with the draft legal-review banner and clickable support email", () => {
    render(
      <MemoryRouter initialEntries={["/privacy"]}>
        <ThemeProvider>
          <I18nProvider>
            <PolicyPage kind="privacy" />
          </I18nProvider>
        </ThemeProvider>
      </MemoryRouter>,
    );

    expect(screen.getByRole("note")).toHaveTextContent(/needs formal legal review/i);
    expect(screen.getByRole("heading", { name: /Privacy Policy/i })).toBeInTheDocument();
    const supportLinks = screen.getAllByRole("link", {
      name: new RegExp(SUPPORT_EMAIL.replace(".", "\\."), "i"),
    });
    expect(supportLinks.some((a) => a.getAttribute("href") === `mailto:${SUPPORT_EMAIL}`)).toBe(true);
  });
});
