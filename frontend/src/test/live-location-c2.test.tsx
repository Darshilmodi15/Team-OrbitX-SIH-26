import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/orca/i18n";
import { LiveLocationProvider } from "@/lib/orca/live-location";
import ServicesPage from "@/pages/ServicesPage";

vi.mock("@/components/SEO", () => ({ SEO: () => null }));
vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: { id: "u-live", name: "Captain Ramesh", mobileNumber: "+919876543210", phoneVerified: false, role: "user" },
    location: {
      coords: { lat: 20.9, lon: 70.37 },
      label: "Veraval",
      area: "coastal",
      distanceToCoastKm: 0,
      source: "search",
    },
  }),
}));

const startLiveLocation = vi.fn();
const updateLiveLocation = vi.fn();
const stopLiveLocation = vi.fn();

vi.mock("@/services/api", () => ({
  apiFetch: vi.fn().mockResolvedValue({ ok: true, json: async () => ({}) }),
  broadcastSOS: vi.fn().mockResolvedValue({ sos_id: "SOS-LIVE", status: "RECEIVED" }),
  updateSOSDetails: vi.fn(),
  startLiveLocation: (...args: any[]) => startLiveLocation(...args),
  updateLiveLocation: (...args: any[]) => updateLiveLocation(...args),
  stopLiveLocation: (...args: any[]) => stopLiveLocation(...args),
}));

afterEach(() => {
  vi.clearAllMocks();
});

describe("Part C2: Explicit-consent live location sharing", () => {
  it("requires explicit consent, explains locked-screen/browser-closed limit, watches GPS, shows active banner, and stops cleanly", async () => {
    let watchCb: PositionCallback | null = null;
    const watchPosition = vi.fn((success: PositionCallback) => {
      watchCb = success;
      success({
        coords: {
          latitude: 20.901111,
          longitude: 70.371111,
          accuracy: 10,
          speed: 3.1,
          heading: 210,
          altitude: null,
          altitudeAccuracy: null,
          toJSON: () => ({}),
        },
        timestamp: Date.now(),
        toJSON: () => ({}),
      } as GeolocationPosition);
      return 77;
    });
    const clearWatch = vi.fn();
    Object.defineProperty(navigator, "geolocation", {
      configurable: true,
      value: { watchPosition, clearWatch, getCurrentPosition: vi.fn() },
    });

    startLiveLocation.mockResolvedValue({
      is_active: true,
      session_id: "LIVE-TEST001",
      expires_at: new Date(Date.now() + 7200_000).toISOString(),
      point_count: 1,
      latest_point: { lat: 20.901111, lon: 70.371111, accuracy_m: 10, recorded_at: new Date().toISOString() },
      trail: [],
    });
    updateLiveLocation.mockResolvedValue({
      is_active: true,
      session_id: "LIVE-TEST001",
      expires_at: new Date(Date.now() + 7200_000).toISOString(),
      point_count: 2,
      latest_point: { lat: 20.905555, lon: 70.375555, accuracy_m: 8, recorded_at: new Date().toISOString() },
      trail: [],
    });
    stopLiveLocation.mockResolvedValue({ stopped: true, stopped_at: new Date().toISOString() });

    render(
      <MemoryRouter>
        <I18nProvider>
          <LiveLocationProvider>
            <ServicesPage />
          </LiveLocationProvider>
        </I18nProvider>
      </MemoryRouter>,
    );

    // Honest web browser limit notice is clearly visible
    expect(screen.getByText(/cannot track your phone when the screen is locked or the browser is closed/i)).toBeInTheDocument();

    // Start button disabled until explicit consent checked
    const startBtn = screen.getByRole("button", { name: /Start live sharing/i });
    expect(startBtn).toBeDisabled();

    fireEvent.click(screen.getByRole("checkbox", { name: /explicitly consent to share my live GPS track/i }));
    expect(startBtn).toBeEnabled();

    fireEvent.click(startBtn);

    await waitFor(() => {
      expect(startLiveLocation).toHaveBeenCalledWith(
        expect.objectContaining({
          consent_confirmed: true,
          lat: 20.901111,
          lon: 70.371111,
          accuracy_m: 10,
          duration_minutes: 120,
        }),
      );
    });
    expect(watchPosition).toHaveBeenCalledWith(
      expect.any(Function),
      expect.any(Function),
      expect.objectContaining({ enableHighAccuracy: true }),
    );

    // Visible "Sharing live until you stop" banner appears in AppShell AND Services card
    const banners = await screen.findAllByText(/Sharing live until you stop/i);
    expect(banners.length).toBeGreaterThanOrEqual(2);

    // Stop sharing clears geolocation watcher and notifies backend
    const stopButtons = screen.getAllByRole("button", { name: /Stop sharing/i });
    await act(async () => {
      fireEvent.click(stopButtons[0]);
    });

    await waitFor(() => {
      expect(clearWatch).toHaveBeenCalledWith(77);
      expect(stopLiveLocation).toHaveBeenCalledWith("LIVE-TEST001");
    });
    expect(watchCb).not.toBeNull();
    expect(screen.queryByText(/Sharing live until you stop/i)).not.toBeInTheDocument();
  });
});
