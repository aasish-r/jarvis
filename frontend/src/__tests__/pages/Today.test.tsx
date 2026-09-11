import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../hooks/useGCalConnection", () => ({
  useGCalConnection: () => ({ data: undefined }),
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
    send: vi.fn(),
    clear: vi.fn(),
  }),
}));

import { Today } from "../../pages/Today";

describe("Today", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-07-27T12:00:00"));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("renders the date and the Assistant Conversation as the entry point", () => {
    render(<Today />);

    expect(screen.getByText(/Monday/i)).toBeInTheDocument();
    expect(screen.getByTestId("conversation-transcript")).toBeInTheDocument();
    expect(screen.getByLabelText("Message Jarvis")).toBeInTheDocument();
  });
});
