import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { getConversation, streamTurn } from "../../api/conversation";
import { useConversation } from "../../hooks/useConversation";
import type { ConversationEvent } from "../../types/conversation";

vi.mock("../../api/conversation", () => ({
  getConversation: vi.fn(async () => ({
    id: "c1",
    status: "active",
    messages: [],
  })),
  clearConversation: vi.fn(async () => ({
    id: "c2",
    status: "active",
    messages: [],
  })),
  streamTurn: vi.fn(),
  invokeAction: vi.fn(async () => ({ status: "executed" })),
}));

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

describe("useConversation", () => {
  it("re-surfaces the latest persisted panel view after reload", async () => {
    vi.mocked(getConversation).mockResolvedValueOnce({
      id: "c1",
      status: "active",
      messages: [
        {
          id: "m1",
          role: "assistant",
          content: "Here are your tasks.",
          created_at: "2026-09-13T10:00:00Z",
          view_references: [
            { component_id: "tasks.list", title: "Task list", params: {} },
          ],
        },
      ],
    });

    const { result } = renderHook(() => useConversation(), { wrapper });
    await waitFor(() =>
      expect(result.current.activeView?.component_id).toBe("tasks.list"),
    );
  });

  it("accumulates streamed tokens while a turn is in flight", async () => {
    let emit!: (event: ConversationEvent) => void;
    let finish!: () => void;
    vi.mocked(streamTurn).mockImplementation(
      (_message, onEvent) =>
        new Promise<void>((resolve) => {
          emit = onEvent;
          finish = resolve;
        }),
    );

    const { result } = renderHook(() => useConversation(), { wrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));

    let sendPromise: Promise<void> = Promise.resolve();
    act(() => {
      sendPromise = result.current.send("hi");
    });

    act(() => {
      emit({ type: "token", text: "Hel" });
      emit({ type: "token", text: "lo" });
    });
    expect(result.current.streamingText).toBe("Hello");

    await act(async () => {
      emit({ type: "done", message_id: "m1" });
      finish();
      await sendPromise;
    });
    expect(result.current.isStreaming).toBe(false);
    expect(result.current.error).toBeNull();
  });

  it("collects View References streamed during a turn", async () => {
    let emit!: (event: ConversationEvent) => void;
    let finish!: () => void;
    vi.mocked(streamTurn).mockImplementation(
      (_message, onEvent) =>
        new Promise<void>((resolve) => {
          emit = onEvent;
          finish = resolve;
        }),
    );

    const { result } = renderHook(() => useConversation(), { wrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));

    let sendPromise: Promise<void> = Promise.resolve();
    act(() => {
      sendPromise = result.current.send("show my tasks");
    });

    act(() => {
      emit({
        type: "view",
        view: { component_id: "tasks.list", title: "Task list", params: {} },
      });
    });
    expect(result.current.liveViews).toEqual([
      { component_id: "tasks.list", title: "Task list", params: {} },
    ]);

    await act(async () => {
      finish();
      await sendPromise;
    });
    expect(result.current.liveViews).toEqual([]);
  });

  it("surfaces an error event from the stream", async () => {
    vi.mocked(streamTurn).mockImplementation(async (_message, onEvent) => {
      onEvent({ type: "error", message: "model exploded" });
    });

    const { result } = renderHook(() => useConversation(), { wrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));

    await act(async () => {
      await result.current.send("hi");
    });

    expect(result.current.error).toBe("model exploded");
  });
});
