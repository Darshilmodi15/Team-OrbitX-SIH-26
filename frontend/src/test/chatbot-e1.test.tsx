import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/orca/i18n";
import AssistantPage from "@/pages/AssistantPage";

vi.mock("@/components/orca/AppShell", () => ({ AppShell: ({ children }: any) => <>{children}</> }));
vi.mock("@/components/SEO", () => ({ SEO: () => null }));
vi.mock("@/components/orca/AppearanceMenu", () => ({ AppearanceMenu: () => null, TextSizeControls: () => null }));
vi.mock("@/lib/orca/session", () => ({
  useSession: () => ({
    user: { id: "u-e1", name: "Fisher" },
    location: { coords: { lat: 18.922, lon: 72.8347 }, label: "Mumbai" },
  }),
}));
vi.mock("@/lib/orca/snapshot", async (orig) => ({
  ...(await orig<any>()),
  fetchSnapshotById: vi.fn(),
  useMarineSnapshot: () => ({ snapshot: undefined, adopt: vi.fn(), refetch: vi.fn() }),
}));
vi.mock("@/services/api", () => ({
  fetchConversations: vi.fn(),
  fetchConversation: vi.fn(),
  createConversation: vi.fn(),
  sendChatMessage: vi.fn(),
  deleteConversation: vi.fn(),
  transcribeVoiceAudio: vi.fn(),
  synthesizeVoiceAudio: vi.fn(),
}));

import { createConversation, fetchConversations, sendChatMessage } from "@/services/api";

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(fetchConversations).mockResolvedValue([]);
  vi.mocked(createConversation).mockResolvedValue({ id: "conv-e1-thread" });
  vi.mocked(sendChatMessage)
    .mockResolvedValueOnce({ answer: "Hello! How can I help?", language: "en" })
    .mockResolvedValueOnce({ answer: "PFZ stands for Potential Fishing Zone.", language: "en" });
  Element.prototype.scrollIntoView = vi.fn();
});

it("sends session_id and prior conversation history on follow-up messages in the same thread", async () => {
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

  // Turn 1: empty history
  fireEvent.change(input, { target: { value: "Hello" } });
  fireEvent.keyDown(input, { key: "Enter", shiftKey: false });
  expect(await screen.findByText("Hello! How can I help?")).toBeInTheDocument();
  expect(sendChatMessage).toHaveBeenNthCalledWith(
    1,
    expect.objectContaining({
      session_id: "conv-e1-thread",
      history: [],
    }),
  );

  // Turn 2: includes prior user + assistant turns and same session_id
  fireEvent.change(input, { target: { value: "What does PFZ mean?" } });
  fireEvent.keyDown(input, { key: "Enter", shiftKey: false });
  expect(await screen.findByText("PFZ stands for Potential Fishing Zone.")).toBeInTheDocument();
  await waitFor(() => {
    expect(sendChatMessage).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({
        session_id: "conv-e1-thread",
        history: [
          { role: "user", text: "Hello" },
          { role: "assistant", text: "Hello! How can I help?" },
        ],
      }),
    );
  });
});
