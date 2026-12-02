import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/orca/i18n";
import { LiveLocationProvider, SIMULATION_TICK_MS } from "@/lib/orca/live-location";
import EmergencySOSModal from "@/components/EmergencySOSModal";
import ServicesPage from "@/pages/ServicesPage";
import { sampleBoatTrackStep } from "@/lib/orca/boat-simulation";

vi.mock("@/components/SEO", () => ({ SEO: () => null }));
vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: {
      id: "USR-DEMO-01",
      name: "Captain Ramesh Koli",
      email: "fisherman@matsya.app",
      mobileNumber: "+919876543210",
      phoneVerified: false,
      role: "user",
    },
    location: {
      coords: { lat: 20.9, lon: 70.37 },
      label: "Veraval",
      area: "coastal",
      distanceToCoastKm: 0,
      source: "search",
    },
  }),
}));

const broadcastSOS = vi.fn().mockResolvedValue({ sos_id: "SOS-SHOULD-NOT-FIRE", status: "RECEIVED" });

vi.mock("@/services/api", () => ({
  apiFetch: vi.fn().mockResolvedValue({ ok: true, json: async () => ({}) }),
  broadcastSOS: (...args: any[]) => broadcastSOS(...args),
  updateSOSDetails: vi.fn(),
  startLiveLocation: vi.fn(),
  updateLiveLocation: vi.fn(),
  stopLiveLocation: vi.fn(),
}));

afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe("Part C3: Simulation mode for demo accounts", () => {
  it("advances boat track position with realistic accuracy, speed, and heading across steps", () => {
    const step0 = sampleBoatTrackStep("veraval", 0, 1764000000000);
    const step1 = sampleBoatTrackStep("veraval", 1, 1764000002000);
    expect(step1.fix.lat).not.toBe(step0.fix.lat);
    expect(step1.fix.lon).not.toBe(step0.fix.lon);
    expect(step0.fix.accuracyM).toBeGreaterThanOrEqual(6);
    expect(step0.fix.accuracyM).toBeLessThanOrEqual(20);
    expect(step0.fix.speedMps).toBeGreaterThan(2);
    expect(step0.fix.headingDeg).toBeGreaterThanOrEqual(0);
    expect(step0.fix.headingDeg).toBeLessThan(360);
  });

  it("shows 'Simulation, not live', replays moving coordinates, and strictly disables SOS recording while active", () => {
    vi.useFakeTimers();

    render(
      <MemoryRouter>
        <I18nProvider>
          <LiveLocationProvider>
            <ServicesPage />
          </LiveLocationProvider>
        </I18nProvider>
      </MemoryRouter>,
    );

    const startSimBtn = screen.getByRole("button", { name: /Start boat simulation/i });
    fireEvent.click(startSimBtn);

    // Clear "Simulation, not live" label appears prominently
    expect(screen.getAllByText(/Simulation, not live/i).length).toBeGreaterThanOrEqual(2);

    // Initial simulated position rendered
    const step0 = sampleBoatTrackStep("veraval", 0);
    expect(
      screen.getAllByText(new RegExp(step0.fix.lat.toFixed(6))).length,
    ).toBeGreaterThanOrEqual(1);

    // SOS button is strictly disabled while simulating
    const sosBtn = screen.getByRole("button", { name: /SOS disabled in simulation/i });
    expect(sosBtn).toBeDisabled();
    fireEvent.click(sosBtn);
    expect(broadcastSOS).not.toHaveBeenCalled();

    // Advance one simulation tick -> marker coordinates move along the coastal route
    act(() => {
      vi.advanceTimersByTime(SIMULATION_TICK_MS);
    });
    const step1 = sampleBoatTrackStep("veraval", 1);
    expect(
      screen.getAllByText(new RegExp(step1.fix.lat.toFixed(6))).length,
    ).toBeGreaterThanOrEqual(1);

    // Stopping simulation re-enables SOS cleanly
    const stopButtons = screen.getAllByRole("button", { name: /Stop simulation/i });
    fireEvent.click(stopButtons[0]);
    expect(screen.queryByRole("button", { name: /SOS disabled in simulation/i })).not.toBeInTheDocument();
  });

  it("blocks SOS submission inside EmergencySOSModal when isSimulating is true while preserving 112 and 1554 dial links", () => {
    render(
      <I18nProvider>
        <EmergencySOSModal
          isOpen
          onClose={() => {}}
          userLocation={{ lat: 20.88, lon: 70.35 }}
          locationName="Veraval"
          locationSource="gps"
          isSimulating
        />
      </I18nProvider>,
    );

    expect(screen.getByRole("alert")).toHaveTextContent(/Simulation, not live/i);
    const submitBtn = screen.getByRole("button", { name: /SOS disabled in simulation/i });
    expect(submitBtn).toBeDisabled();
    fireEvent.click(submitBtn);
    expect(broadcastSOS).not.toHaveBeenCalled();
    expect(screen.getByRole("link", { name: /Call 112/i })).toHaveAttribute("href", "tel:112");
    expect(screen.getByRole("link", { name: /1554/i })).toHaveAttribute("href", "tel:1554");
  });
});
