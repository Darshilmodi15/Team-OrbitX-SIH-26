import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/orca/i18n";
import ServicesPage from "@/pages/ServicesPage";
import {
  buildLocationSharePayload,
  evaluateFixQuality,
  formatPreciseCoords,
  mapGeolocationError,
} from "@/lib/orca/location-share";

vi.mock("@/components/orca/AppShell", () => ({ AppShell: ({ children }: any) => <>{children}</> }));
vi.mock("@/components/SEO", () => ({ SEO: () => null }));
vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: { id: "u1", name: "Ramesh Koli", mobileNumber: "+919876543210", phoneVerified: false, role: "user" },
    location: {
      coords: { lat: 18.922, lon: 72.8347 },
      label: "Mumbai",
      area: "coastal",
      distanceToCoastKm: 0,
      source: "search",
    },
  }),
}));
vi.mock("@/services/api", () => ({
  broadcastSOS: vi.fn().mockResolvedValue({ sos_id: "SOS-C1-TEST", status: "RECEIVED" }),
  updateSOSDetails: vi.fn(),
}));

import { broadcastSOS } from "@/services/api";

afterEach(() => {
  vi.clearAllMocks();
});

describe("Part C1: High-accuracy GPS location sharing", () => {
  it("formats 6-decimal GPS coordinates, accuracy, speed, heading, and Google Maps / WhatsApp / SMS links preferring GPS over selected city", () => {
    const payload = buildLocationSharePayload({
      gpsFix: {
        lat: 20.9012345,
        lon: 70.3712349,
        accuracyM: 12.4,
        speedMps: 4.5,
        headingDeg: 225,
        timestamp: 1764000000000,
      },
      selectedLocation: {
        coords: { lat: 18.922, lon: 72.8347 },
        label: "Mumbai",
        area: "coastal",
        distanceToCoastKm: 0,
        source: "search",
      },
    });

    expect(payload).not.toBeNull();
    expect(payload!.target.source).toBe("gps");
    expect(payload!.mapsUrl).toBe("https://maps.google.com/?q=20.901235,70.371235");
    expect(payload!.text).toContain("20.901235, 70.371235");
    expect(payload!.text).toContain("±12 m");
    expect(payload!.text).toContain("4.5 m/s");
    expect(payload!.text).toContain("225° SW");
    expect(payload!.text).toContain("Selected coastal place: Mumbai");
    expect(payload!.text).not.toContain("18.922000");
    expect(payload!.whatsappUrl).toContain("https://wa.me/?text=");
    expect(payload!.smsUrl).toContain("sms:?body=");
    expect(formatPreciseCoords(20.9, 70.37)).toBe("20.900000, 70.370000");
  });

  it("flags low accuracy (>100m) and stale fixes (>2 min) clearly", () => {
    const now = 1_764_000_300_000;
    const quality = evaluateFixQuality(
      {
        lat: 20.901234,
        lon: 70.371234,
        accuracyM: 240,
        speedMps: null,
        headingDeg: null,
        timestamp: now - 200_000,
      },
      now,
    );
    expect(quality.isLowAccuracy).toBe(true);
    expect(quality.isStale).toBe(true);
    expect(quality.warnings).toHaveLength(2);
    expect(quality.warnings[0]).toMatch(/Low GPS accuracy/i);
    expect(quality.warnings[1]).toMatch(/stale/i);
  });

  it("maps geolocation permission denied, unavailable, and timeout errors cleanly", () => {
    expect(mapGeolocationError({ code: 1 }).kind).toBe("permission_denied");
    expect(mapGeolocationError({ code: 1 }).message).toMatch(/permission was denied/i);
    expect(mapGeolocationError({ code: 2 }).kind).toBe("position_unavailable");
    expect(mapGeolocationError({ code: 3 }).kind).toBe("timeout");
    expect(mapGeolocationError(null).kind).toBe("unsupported");
  });

  it("requests high-accuracy GPS, shows 6 decimals + accuracy + speed + heading + selected place separately, and shares/records GPS instead of city centre", async () => {
    const getCurrentPosition = vi.fn((success: PositionCallback) => {
      success({
        coords: {
          latitude: 20.901234,
          longitude: 70.371234,
          accuracy: 14,
          speed: 3.6,
          heading: 180,
          altitude: null,
          altitudeAccuracy: null,
          toJSON: () => ({}),
        },
        timestamp: Date.now(),
        toJSON: () => ({}),
      } as GeolocationPosition);
    });
    Object.defineProperty(navigator, "geolocation", {
      configurable: true,
      value: { getCurrentPosition },
    });
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });

    render(
      <I18nProvider>
        <ServicesPage />
      </I18nProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: /Get GPS fix/i }));

    await waitFor(() => {
      expect(screen.getByText("20.901234, 70.371234")).toBeInTheDocument();
    });
    expect(getCurrentPosition).toHaveBeenCalledWith(
      expect.any(Function),
      expect.any(Function),
      expect.objectContaining({ enableHighAccuracy: true }),
    );
    expect(screen.getByText("±14 m")).toBeInTheDocument();
    expect(screen.getByText(/3\.6 m\/s/)).toBeInTheDocument();
    expect(screen.getByText(/180° S/)).toBeInTheDocument();
    expect(screen.getByText("Mumbai")).toBeInTheDocument();

    const mapsLink = screen.getByRole("link", { name: /Google Maps/i });
    expect(mapsLink).toHaveAttribute("href", "https://maps.google.com/?q=20.901234,70.371234");
    expect(screen.getByRole("link", { name: /WhatsApp/i }).getAttribute("href")).toContain(
      encodeURIComponent("20.901234, 70.371234"),
    );
    expect(screen.getByRole("link", { name: /^SMS$/i }).getAttribute("href")).toContain(
      encodeURIComponent("20.901234, 70.371234"),
    );

    fireEvent.click(screen.getByRole("button", { name: /Copy location/i }));
    await waitFor(() => expect(writeText).toHaveBeenCalled());
    expect(writeText.mock.calls[0][0]).toContain("20.901234, 70.371234");
    expect(writeText.mock.calls[0][0]).toContain("https://maps.google.com/?q=20.901234,70.371234");

    // SOS also uses the GPS fix rather than Mumbai city centre
    fireEvent.click(screen.getByRole("button", { name: /SOS/i }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Send SOS request" }));
    await waitFor(() => {
      expect(broadcastSOS).toHaveBeenCalledWith(
        expect.objectContaining({
          lat: 20.901234,
          lon: 70.371234,
          location_source: "gps",
        }),
      );
    });
  });

  it("shows permission-denied message and low-accuracy warning when applicable", async () => {
    const getCurrentPosition = vi.fn((_s: PositionCallback, error: PositionErrorCallback) => {
      error({ code: 1, message: "User denied Geolocation", PERMISSION_DENIED: 1, POSITION_UNAVAILABLE: 2, TIMEOUT: 3 });
    });
    Object.defineProperty(navigator, "geolocation", {
      configurable: true,
      value: { getCurrentPosition },
    });

    render(
      <I18nProvider>
        <ServicesPage />
      </I18nProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: /Get GPS fix/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/permission was denied/i);
  });
});
