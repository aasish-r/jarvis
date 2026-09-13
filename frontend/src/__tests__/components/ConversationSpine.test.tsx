import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ConversationSpineProvider } from "../../components/ConversationSpine";
import { SessionResolutionStarter } from "../../components/SessionResolutionStarter";

const mocks = vi.hoisted(() => ({
  startSessionResolution: vi.fn(async () => ({ status: "executed" })),
}));

vi.mock("../../hooks/useConversation", () => ({
  useConversation: () => ({
    conversation: { id: "c1", status: "active", messages: [] },
    loading: false,
    pendingUser: null,
    streamingText: "",
    thinking: false,
    error: null,
    isStreaming: false,
    pendingActionId: null,
    confirmations: [],
    panelSet: [],
    idleViews: [],
    send: vi.fn(),
    clear: vi.fn(),
    startSessionResolution: mocks.startSessionResolution,
    approvePending: vi.fn(),
    rejectPending: vi.fn(),
    undoAction: vi.fn(),
    invokeAction: vi.fn(),
  }),
}));

function LocationProbe() {
  const location = useLocation();
  return <span data-testid="location">{location.pathname + location.search}</span>;
}

function renderAt(entry: string) {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <ConversationSpineProvider>
        <SessionResolutionStarter />
        <LocationProbe />
      </ConversationSpineProvider>
    </MemoryRouter>,
  );
}

describe("ConversationSpine session-resolution starter", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("seeds the session-resolution turn from the check-in query and clears it", async () => {
    renderAt("/?slot_id=block-1&action=checkin");

    await waitFor(() =>
      expect(mocks.startSessionResolution).toHaveBeenCalledWith("block-1"),
    );
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("/"),
    );
    expect(screen.getByTestId("location")).not.toHaveTextContent("slot_id");
  });

  it("ignores the query on a non-home route", async () => {
    renderAt("/planner?slot_id=block-1&action=checkin");

    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("/planner"),
    );
    expect(mocks.startSessionResolution).not.toHaveBeenCalled();
  });

  it("ignores a slot query without the check-in action", async () => {
    renderAt("/?slot_id=block-1");

    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("slot_id=block-1"),
    );
    expect(mocks.startSessionResolution).not.toHaveBeenCalled();
  });
});
