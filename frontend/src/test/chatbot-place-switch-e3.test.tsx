import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/orca/i18n";
import AssistantPage from "@/pages/AssistantPage";

vi.mock("@/components/orca/AppShell", () => ({ AppShell: ({ children }: any) => <>{children}</> }));
vi.mock("@/components/SEO", () => ({ SEO: () => null }));
vi.mock("@/components/orca/AppearanceMenu", () => ({ AppearanceMenu: () => null, TextSizeControls: () => null }));

const setLocation = vi.fn();
const refetchSnapshot = vi.fn();

vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: { id: "u-e3", name: "Fisher" },
    location: { coords: { lat: 18.922, lon: 72.8347 }, label: "Mumbai" },
    setLocation,
  }),
}));
vi.mock("@/lib/orca/snapshot", async (orig) => ({
  ...(await orig<any>()),
  fetchSnapshotById: vi.fn(),
  useMarineSnapshot: () => ({ snapshot: undefined, adopt: vi.fn(), refetch: refetchSnapshot }),
}));
vi.mock("@/services/api", () => ({
  fetchConversations: vi.fn(),
  fetchConversation: vi.fn(),
  createConversation: vi.fn(),
  sendChatMessage: vi.fn(),
  saveSelectedLocation: vi.fn(),
  deleteConversation: vi.fn(),
  transcribeVoiceAudio: vi.fn(),
  synthesizeVoiceAudio: vi.fn(),
}));

import {
  createConversation,
  fetchConversations,
  saveSelectedLocation,
  sendChatMessage,
} from "@/services/api";

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(fetchConversations).mockResolvedValue([]);
  vi.mocked(createConversation).mockResolvedValue({ id: "conv-e3" });
  vi.mocked(saveSelectedLocation).mockResolvedValue({
    is_coastal_supported: true,
    distance_to_coast_km: 1.2,
    coastal_region: "Kerala",
  });
  vi.mocked(sendChatMessage).mockResolvedValue({
    answer: "I have live data for Mumbai only. Switch the place on the map to ask about Kochi.",
    language: "en",
    intent: "location_mismatch",
    switch_location: {
      selected_place: "Mumbai",
      requested_place: "Kochi",
      lat: 9.9312,
      lon: 76.2673,
      is_coastal: true,
      region: "Kerala",
    },
  });
  Element.prototype.scrollIntoView = vi.fn();
});

it("shows the switch-place button for another place and switches location when clicked", async () => {
  render(
    <MemoryRouter initialEntries={["/assistant"]}>
      <I18nProvider>
        <Routes>
          <Route path="/assistant" element={<AssistantPage />} />
          <Route path="/assistant/c/:conversationId" element={<AssistantPage />} />
        </Routes>
      </I18nProvider>
    </MemoryRouter>,
  );

  const input = screen.getByPlaceholderText(
    "Ask Sagar Mitra about sea conditions, weather, or safety…",
  );
  fireEvent.change(input, { target: { value: "What are the waves in Kochi?" } });
  fireEvent.keyDown(input, { key: "Enter", shiftKey: false });

  expect(
    await screen.findByText(
      /I have live data for Mumbai only\. Switch the place on the map to ask about Kochi\./,
    ),
  ).toBeInTheDocument();

  const switchBtn = screen.getByRole("button", { name: /Switch to Kochi/i });
  fireEvent.click(switchBtn);

  await waitFor(() => {
    expect(saveSelectedLocation).toHaveBeenCalledWith(9.9312, 76.2673);
    expect(setLocation).toHaveBeenCalledWith(
      expect.objectContaining({
        coords: { lat: 9.9312, lon: 76.2673 },
        label: "Kochi",
        area: "coastal",
      }),
    );
  });

  expect(await screen.findByText(/Switched to Kochi/i)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Ask again for Kochi/i })).toBeInTheDocument();
});
