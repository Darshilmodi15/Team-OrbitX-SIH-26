import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { getAssistantPersona } from "@/lib/brand";
import { I18nProvider, type LangCode } from "@/lib/orca/i18n";
import { traceCopy } from "@/lib/orca/trace-copy";
import { OperationalTrace } from "@/components/orca/OperationalTrace";

const ALL_LANGS: LangCode[] = ["en", "gu", "hi", "mr", "ta", "te", "ml", "bn", "kn", "or", "pa"];

describe("Part E4: Localized assistant trace panel title and ORCA engine note", () => {
  it("uses localized assistant name (never ORCA) in title and mentions both assistant and ORCA in engineNote across all 11 languages", () => {
    for (const lang of ALL_LANGS) {
      const persona = getAssistantPersona(lang);
      const title = traceCopy(lang, "title");
      const engineNote = traceCopy(lang, "engineNote");

      expect(title).toContain(persona.display);
      expect(title).not.toContain("ORCA");
      expect(engineNote).toContain(persona.display);
      expect(engineNote).toContain("ORCA");
    }

    expect(traceCopy("en", "title")).toBe("How Sagar Mitra reached this answer");
    expect(traceCopy("en", "engineNote")).toBe(
      "Sagar Mitra is Matsya's assistant, powered by ORCA, the reasoning system behind it.",
    );
  });

  it("renders the updated summary title and engine explanation inside OperationalTrace", () => {
    localStorage.setItem("orca.lang", "en");
    render(
      <I18nProvider>
        <OperationalTrace
          trace={[
            {
              stage: "Language selection",
              provider: "Matsya language layer",
              status: "complete",
              latency_ms: 4.2,
              timestamp: "2026-12-02T12:00:00Z",
              detail: "en",
            },
          ]}
        />
      </I18nProvider>,
    );

    expect(screen.getByText("How Sagar Mitra reached this answer")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Sagar Mitra is Matsya's assistant, powered by ORCA, the reasoning system behind it.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("How ORCA reached this answer")).not.toBeInTheDocument();
  });
});
