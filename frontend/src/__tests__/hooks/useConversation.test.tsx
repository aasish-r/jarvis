import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  clearConversation,
  getConversation,
  seedSuggestionReview,
  streamTurn,
} from "../../api/conversation";
import { useConversation } from "../../hooks/useConversation";
import { queryKeys } from "../../lib/queryKeys";
import type {
  ConversationEvent,
  ViewReference,
} from "../../types/conversation";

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
  seedSuggestionReview: vi.fn(async () => ({ status: "executed" })),
  approvePendingAction: vi.fn(async () => ({ status: "approved" })),
  rejectPendingAction: vi.fn(async () => ({ status: "rejected" })),
  undoAction: vi.fn(async () => ({ status: "undone" })),
}));

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

function view(componentId: string, title = componentId): ViewReference {
  return { component_id: componentId, title, params: {} };
}

function persistedConversation(...viewReferences: ViewReference[][]) {
  return {
    id: "c1",
    status: "active",
    messages: viewReferences.map((refs, index) => ({
      id: `m${index + 1}`,
      role: "assistant" as const,
      content: `turn ${index + 1}`,
      created_at: `2026-09-13T10:0${index}:00Z`,
      view_references: refs,
    })),
  };
}

function componentIds(result: { current: { panelSet: ViewReference[] } }) {
  return result.current.panelSet.map((reference) => reference.component_id);
}

/** Captures the stream callback so a test can drive events by hand. */
function controllableStream() {
  let emit!: (event: ConversationEvent) => void;
  let finish!: () => void;
  vi.mocked(streamTurn).mockImplementation(
    (_message, onEvent) =>
      new Promise<void>((resolve) => {
        emit = onEvent;
        finish = resolve;
      }),
  );
  return {
    emit: (event: ConversationEvent) => emit(event),
    finish: () => finish(),
  };
}

describe("useConversation", () => {
  beforeEach(() => {
    vi.mocked(getConversation).mockResolvedValue({
      id: "c1",
      status: "active",
      messages: [],
    });
    vi.mocked(clearConversation).mockResolvedValue({
      id: "c2",
      status: "active",
      messages: [],
    });
    vi.mocked(streamTurn).mockReset();
  });

  it("rebuilds the last Panel Set from the most recent assistant turn on reload", async () => {
    vi.mocked(getConversation).mockResolvedValue(
      persistedConversation(
        [view("goals.list")],
        [view("tasks.list"), view("fitness.weight_trend")],
      ),
    );

    const { result } = renderHook(() => useConversation(), { wrapper });

    await waitFor(() =>
      expect(componentIds(result)).toEqual([
        "tasks.list",
        "fitness.weight_trend",
      ]),
    );
  });

  it("replaces the Panel Set when a turn emits views", async () => {
    vi.mocked(getConversation).mockResolvedValue(
      persistedConversation([view("goals.list")]),
    );
    const stream = controllableStream();

    const { result } = renderHook(() => useConversation(), { wrapper });
    await waitFor(() => expect(componentIds(result)).toEqual(["goals.list"]));

    let sendPromise: Promise<boolean> = Promise.resolve(true);
    act(() => {
      sendPromise = result.current.send("show my tasks");
    });
    act(() => {
      stream.emit({ type: "view", view: view("tasks.list") });
    });

    expect(componentIds(result)).toEqual(["tasks.list"]);

    await act(async () => {
      stream.finish();
      await sendPromise;
    });
    expect(componentIds(result)).toEqual(["tasks.list"]);
  });

  it("applies the declared effects a turn streams", async () => {
    const stream = controllableStream();
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const invalidateSpy = vi.spyOn(client, "invalidateQueries");
    const localWrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );

    const { result } = renderHook(() => useConversation(), {
      wrapper: localWrapper,
    });
    await waitFor(() => expect(result.current.loading).toBe(false));

    let sendPromise: Promise<boolean> = Promise.resolve(true);
    act(() => {
      sendPromise = result.current.send("start focus");
    });
    act(() => {
      stream.emit({ type: "view", view: view("planner.dayCalendar") });
      stream.emit({
        type: "data_changed",
        effects: ["dayPlan:2026-09-16", "tasks"],
      });
    });
    await act(async () => {
      stream.finish();
      await sendPromise;
    });

    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: queryKeys.dayPlan("2026-09-16"),
    });
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: queryKeys.tasks.backlog(),
    });
  });

  it("leaves the day plan alone when a turn declares no effects", async () => {
    const stream = controllableStream();
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const invalidateSpy = vi.spyOn(client, "invalidateQueries");
    const localWrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );

    const { result } = renderHook(() => useConversation(), {
      wrapper: localWrapper,
    });
    await waitFor(() => expect(result.current.loading).toBe(false));

    let sendPromise: Promise<boolean> = Promise.resolve(true);
    act(() => {
      sendPromise = result.current.send("show my tasks");
    });
    act(() => {
      stream.emit({ type: "view", view: view("tasks.list") });
    });
    await act(async () => {
      stream.finish();
      await sendPromise;
    });

    expect(invalidateSpy).not.toHaveBeenCalledWith({
      queryKey: queryKeys.dayPlan(),
    });
  });

  it("retains the Panel Set when a turn emits no views", async () => {
    vi.mocked(getConversation).mockResolvedValue(
      persistedConversation([view("goals.list")]),
    );

    const { result } = renderHook(() => useConversation(), { wrapper });
    await waitFor(() => expect(componentIds(result)).toEqual(["goals.list"]));

    vi.mocked(streamTurn).mockImplementation(async (_message, onEvent) => {
      onEvent({ type: "token", text: "Just chatting." });
    });

    await act(async () => {
      await result.current.send("hello");
    });

    expect(componentIds(result)).toEqual(["goals.list"]);
  });

  it("keeps a staged confirmation out of the Panel Set and counts it as waiting", async () => {
    vi.mocked(getConversation).mockResolvedValue(
      persistedConversation([view("goals.list")]),
    );
    const { result } = renderHook(() => useConversation(), { wrapper });
    await waitFor(() => expect(componentIds(result)).toEqual(["goals.list"]));

    vi.mocked(streamTurn).mockImplementation(async (_message, onEvent) => {
      onEvent({
        type: "confirmation",
        pending_action_id: "p1",
        view: {
          component_id: "assistant.confirmation",
          title: "Confirm action",
          params: { pending_action_id: "p1", summary: "Delete it" },
        },
      });
    });
    await act(async () => {
      await result.current.send("delete it");
    });

    expect(componentIds(result)).toEqual(["goals.list"]);
    expect(result.current.unsavedConfirmations).toHaveLength(1);
    expect(result.current.awaitingApproval).toBe(1);

    await act(async () => {
      await result.current.rejectPending("p1");
    });

    expect(result.current.unsavedConfirmations).toHaveLength(0);
    expect(result.current.awaitingApproval).toBe(0);
  });

  it("counts a saved pending confirmation once, not as unsaved, and never as a Pane view", async () => {
    vi.mocked(getConversation).mockResolvedValue(
      persistedConversation([
        view("tasks.list"),
        {
          component_id: "assistant.confirmation",
          title: "Confirm action",
          params: { pending_action_id: "p1", status: "pending" },
        },
      ]),
    );
    const { result } = renderHook(() => useConversation(), { wrapper });

    await waitFor(() => expect(result.current.awaitingApproval).toBe(1));
    expect(result.current.unsavedConfirmations).toHaveLength(0);
    expect(componentIds(result)).toEqual(["tasks.list"]);
  });

  it("clears the streamed reply when the server retracts it", async () => {
    const stream = controllableStream();

    const { result } = renderHook(() => useConversation(), { wrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));

    let sendPromise: Promise<boolean> = Promise.resolve(true);
    act(() => {
      sendPromise = result.current.send("log my snack");
    });
    act(() => {
      stream.emit({ type: "token", text: "Logged your snack." });
    });
    expect(result.current.streamingText).toBe("Logged your snack.");

    act(() => {
      stream.emit({ type: "reset" });
      stream.emit({ type: "token", text: "I need a portion size." });
    });
    expect(result.current.streamingText).toBe("I need a portion size.");

    await act(async () => {
      stream.finish();
      await sendPromise;
    });
  });

  it("dedupes a turn's views by component, preserving order", async () => {
    const stream = controllableStream();

    const { result } = renderHook(() => useConversation(), { wrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));

    let sendPromise: Promise<boolean> = Promise.resolve(true);
    act(() => {
      sendPromise = result.current.send("show things");
    });
    act(() => {
      stream.emit({ type: "view", view: view("tasks.list") });
      stream.emit({ type: "view", view: view("goals.list") });
      stream.emit({ type: "view", view: view("tasks.list") });
    });

    expect(componentIds(result)).toEqual(["tasks.list", "goals.list"]);

    await act(async () => {
      stream.finish();
      await sendPromise;
    });
  });

  it("resets the Panel Set to idle on explicit clear", async () => {
    vi.mocked(getConversation).mockResolvedValue(
      persistedConversation([view("goals.list")]),
    );

    const { result } = renderHook(() => useConversation(), { wrapper });
    await waitFor(() => expect(componentIds(result)).toEqual(["goals.list"]));

    await act(async () => {
      await result.current.clear();
    });

    expect(result.current.panelSet).toEqual([]);
  });

  it("accumulates streamed tokens while a turn is in flight", async () => {
    const stream = controllableStream();

    const { result } = renderHook(() => useConversation(), { wrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));

    let sendPromise: Promise<boolean> = Promise.resolve(true);
    act(() => {
      sendPromise = result.current.send("hi");
    });

    act(() => {
      stream.emit({ type: "token", text: "Hel" });
      stream.emit({ type: "token", text: "lo" });
    });
    expect(result.current.streamingText).toBe("Hello");

    await act(async () => {
      stream.emit({ type: "done", message_id: "m1" });
      stream.finish();
      await sendPromise;
    });
    expect(result.current.isStreaming).toBe(false);
    expect(result.current.error).toBeNull();
  });

  it("seeds a suggestion-review turn and surfaces its view", async () => {
    vi.mocked(seedSuggestionReview).mockResolvedValue({
      status: "executed",
      message_id: "m-seed",
      views: [view("suggestions.review", "Review suggestion")],
    });

    const { result } = renderHook(() => useConversation(), { wrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));

    await act(async () => {
      await result.current.startSuggestionReview("sug-1");
    });

    expect(seedSuggestionReview).toHaveBeenCalledWith("sug-1");
    expect(componentIds(result)).toEqual(["suggestions.review"]);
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
