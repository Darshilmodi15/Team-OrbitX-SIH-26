import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/orca/i18n";
import { IncidentCard } from "@/components/orca/IncidentCard";
import ServicesPage from "@/pages/ServicesPage";

vi.mock("@/components/orca/AppShell", () => ({ AppShell: ({ children }: any) => <>{children}</> }));
vi.mock("@/components/SEO", () => ({ SEO: () => null }));
vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: {
      id: "u-c4",
      name: "Captain Ramesh Koli",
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

const broadcastSOS = vi.fn().mockResolvedValue({
  sos_id: "SOS-C4-PRECISE",
  status: "RECEIVED",
  assigned_mrcc: "MRCC Mumbai",
  mayday_message: "MAYDAY, MAYDAY, MAYDAY.\nPRECISE GPS: 20.912345, 70.382345.",
});

vi.mock("@/services/api", () => ({
  broadcastSOS: (...args: any[]) => broadcastSOS(...args),
  updateSOSDetails: vi.fn(),
}));

afterEach(() => {
  vi.clearAllMocks();
});

describe("Part C4: Precise SOS record & Officer Portal display", () => {
  it("submits 6-decimal GPS coordinates, accuracy, fix timestamp, reporter name and phone from Services SOS flow", async () => {
    const fixedTime = Date.UTC(2026, 11, 2, 9, 30, 0);
    Object.defineProperty(navigator, "geolocation", {
      configurable: true,
      value: {
        getCurrentPosition: vi.fn((success: PositionCallback) => {
          success({
            coords: {
              latitude: 20.912345,
              longitude: 70.382345,
              accuracy: 12,
              speed: 2.5,
              heading: 190,
              altitude: null,
              altitudeAccuracy: null,
              toJSON: () => ({}),
            },
            timestamp: fixedTime,
            toJSON: () => ({}),
          } as GeolocationPosition);
        }),
      },
    });

    render(
      <I18nProvider>
        <ServicesPage />
      </I18nProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: /SOS/i }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("20.912345, 70.382345");
    expect(dialog).toHaveTextContent("±12 m");
    expect(dialog).toHaveTextContent("Captain Ramesh Koli");
    expect(dialog).toHaveTextContent("+919876543210");
    expect(dialog).toHaveTextContent(/does not dispatch rescue services/i);

    fireEvent.click(screen.getByRole("button", { name: "Send SOS request" }));
    await waitFor(() => {
      expect(broadcastSOS).toHaveBeenCalledWith(
        expect.objectContaining({
          lat: 20.912345,
          lon: 70.382345,
          accuracy_m: 12,
          location_timestamp: new Date(fixedTime).toISOString(),
          location_source: "gps",
          location_name: "Veraval",
          reporter_name: "Captain Ramesh Koli",
          contact_phone: "+919876543210",
        }),
      );
    });
  });

  it("displays precise 6-decimal coords, accuracy, low-accuracy flag, timestamp, reporter name, phone + Not verified badge, and non-dispatch notice in Officer Portal IncidentCard", () => {
    render(
      <I18nProvider>
        <IncidentCard
          incident={{
            sos_id: "SOS-OFF-01",
            status: "RECEIVED",
            broadcast_timestamp: "2026-12-02T09:30:10+00:00",
            assigned_mrcc: "MRCC Mumbai — Tel: 1554",
            mayday_message: "MAYDAY TEST",
            recorded_telemetry: {
              lat: 20.912345,
              lon: 70.382345,
              accuracy_m: 145,
              location_timestamp: "2026-12-02T09:30:00+00:00",
              location_name: "Veraval",
              location_source: "gps",
              reporter_name: "Captain Ramesh Koli",
              contact_phone: "+919876543210",
              contact_phone_verified: false,
              emergency_nature: "Engine Failure / Adrift at Sea",
              notes: "Engine failed near Veraval reef",
            },
          }}
        />
      </I18nProvider>,
    );

    expect(screen.getByText("20.912345, 70.382345")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open in Google Maps/i })).toHaveAttribute(
      "href",
      "https://maps.google.com/?q=20.912345,70.382345",
    );
    expect(screen.getByText("±145 m")).toBeInTheDocument();
    expect(screen.getByText("Low accuracy")).toBeInTheDocument();
    expect(screen.getByText("Captain Ramesh Koli")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "+919876543210" })).toHaveAttribute(
      "href",
      "tel:+919876543210",
    );
    expect(screen.getByText("Not verified")).toBeInTheDocument();
    expect(screen.getByText(/Matsya does not dispatch rescue services/i)).toBeInTheDocument();
  });
});
