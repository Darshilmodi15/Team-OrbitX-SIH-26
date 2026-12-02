import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ThemeToggle } from "@/components/orca/ThemeToggle";
import { AppearanceControls, AppearanceMenu } from "@/components/orca/AppearanceMenu";
import { I18nProvider } from "@/lib/orca/i18n";
import { ThemeProvider } from "@/lib/orca/theme";

function mockSystemColorScheme(prefersDark: boolean) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      matches: prefersDark,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  );
}

describe("H7: Separate Sun/Moon ThemeToggle button and text-size-only T button", () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.classList.remove("dark");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    document.documentElement.classList.remove("dark");
  });

  it("defaults to device setting (dark) and one-tap toggles light/dark while persisting choice", async () => {
    mockSystemColorScheme(true);
    const user = userEvent.setup();

    const view = render(
      <ThemeProvider>
        <I18nProvider>
          <ThemeToggle />
          <AppearanceMenu />
        </I18nProvider>
      </ThemeProvider>,
    );

    // Defaults to OS dark mode -> button offers switching to light mode
    expect(document.documentElement).toHaveClass("dark");
    const toggle = screen.getByRole("button", { name: /Switch to light mode/i });
    expect(toggle).toHaveAttribute("aria-pressed", "true");

    // One tap switches to light and remembers in localStorage
    await user.click(toggle);
    expect(document.documentElement).not.toHaveClass("dark");
    expect(localStorage.getItem("orca_theme")).toBe("light");
    expect(screen.getByRole("button", { name: /Switch to dark mode/i })).toHaveAttribute(
      "aria-pressed",
      "false",
    );

    // Remembers light choice across remount even though OS prefers dark
    view.unmount();
    render(
      <ThemeProvider>
        <I18nProvider>
          <ThemeToggle />
        </I18nProvider>
      </ThemeProvider>,
    );
    expect(document.documentElement).not.toHaveClass("dark");
    expect(screen.getByRole("button", { name: /Switch to dark mode/i })).toBeInTheDocument();
  });

  it("is keyboard accessible via Tab + Space/Enter and stays synced with Settings AppearanceControls", async () => {
    mockSystemColorScheme(false);
    const user = userEvent.setup();

    render(
      <ThemeProvider>
        <I18nProvider>
          <ThemeToggle />
          <AppearanceControls />
        </I18nProvider>
      </ThemeProvider>,
    );

    const toggle = screen.getByRole("button", { name: /Switch to dark mode/i });
    toggle.focus();
    expect(toggle).toHaveFocus();

    // Keyboard activation toggles to dark
    await user.keyboard("{Enter}");
    expect(document.documentElement).toHaveClass("dark");
    expect(localStorage.getItem("orca_theme")).toBe("dark");
    expect(screen.getByRole("button", { name: "Dark mode" })).toHaveAttribute("aria-pressed", "true");

    // Space key toggles back to light
    await user.keyboard(" ");
    expect(document.documentElement).not.toHaveClass("dark");
    expect(localStorage.getItem("orca_theme")).toBe("light");
    expect(screen.getByRole("button", { name: "Light mode" })).toHaveAttribute("aria-pressed", "true");
  });
});
