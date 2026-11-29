import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/orca/i18n";
import ServicesPage from "@/pages/ServicesPage";

vi.mock("@/components/orca/AppShell", () => ({ AppShell: ({ children }: any) => <>{children}</> }));
vi.mock("@/components/SEO", () => ({ SEO: () => null }));
vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({ location: { coords: { lat: 20.9, lon: 70.37 }, label: "Veraval" } }),
}));
vi.mock("@/services/api", () => ({
  broadcastSOS: vi.fn().mockResolvedValue({ sos_id: "test", status: "RECEIVED" }),
  updateSOSDetails: vi.fn(),
}));
import { broadcastSOS } from "@/services/api";

afterEach(() => {
  vi.clearAllMocks();
});

it("prefers live high-accuracy GPS fix over selected city centre when GPS is available", async () => {
  const gps = vi.fn((success: PositionCallback) => {
    success({
      coords: {
        latitude: 20.912345,
        longitude: 70.382345,
        accuracy: 11,
        speed: null,
        heading: null,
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
    value: { getCurrentPosition: gps },
  });

  render(
    <I18nProvider>
      <ServicesPage />
    </I18nProvider>,
  );

  fireEvent.click(screen.getByRole("button", { name: /SOS/ }));
  const dialog = await screen.findByRole("dialog");
  expect(dialog).toHaveTextContent("Veraval");
  expect(gps).toHaveBeenCalledWith(
    expect.any(Function),
    expect.any(Function),
    expect.objectContaining({ enableHighAccuracy: true }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Send SOS request" }));
  await waitFor(() => {
    expect(broadcastSOS).toHaveBeenCalledWith(
      expect.objectContaining({
        lat: 20.912345,
        lon: 70.382345,
        location_name: "Veraval",
        location_source: "gps",
      }),
    );
  });
});

it("falls back to confirmed Veraval selection when device GPS permission is denied", async () => {
  const gps = vi.fn((_s: PositionCallback, err: PositionErrorCallback) => {
    err({ code: 1, message: "Denied", PERMISSION_DENIED: 1, POSITION_UNAVAILABLE: 2, TIMEOUT: 3 });
  });
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: { getCurrentPosition: gps },
  });

  render(
    <I18nProvider>
      <ServicesPage />
    </I18nProvider>,
  );

  fireEvent.click(screen.getByRole("button", { name: /SOS/ }));
  expect(await screen.findByRole("dialog")).toHaveTextContent("Veraval");
  fireEvent.click(screen.getByRole("button", { name: "Send SOS request" }));
  await waitFor(() => {
    expect(broadcastSOS).toHaveBeenCalledWith(
      expect.objectContaining({
        lat: 20.9,
        lon: 70.37,
        location_name: "Veraval",
        location_source: "selected",
      }),
    );
  });
});
