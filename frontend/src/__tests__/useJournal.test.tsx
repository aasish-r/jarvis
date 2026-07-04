import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import {
  afterAll,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";
import { extractEntry } from "../api/journal";

vi.mock("../api/journal", () => ({
  getEntry: vi.fn(async () => ({
    date: "2026-05-11",
    text: "Going for a run tomorrow.",
    extraction_status: "pending",
    input_source_id: "src-1",
  })),
  saveEntry: vi.fn(async () => ({
    input_source_id: "src-1",
    saved_at: "2026-05-11T10:00:00Z",
  })),
  extractEntry: vi.fn(async () => ({ suggestion_count: 2 })),
}));

import { useJournal } from "../hooks/useJournal";

function wrapper({
  children,
  queryClient,
}: {
  children: ReactNode;
  queryClient: QueryClient;
}) {
  return (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
}

describe("useJournal.extract", () => {
  beforeAll(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-05-11T12:00:00Z"));
  });

  afterAll(() => {
    vi.useRealTimers();
  });

  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("invalidates the suggestions and count queries after a successful extract", async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");

    const { result } = renderHook(() => useJournal("2026-05-11"), {
      wrapper: ({ children }) => wrapper({ children, queryClient }),
    });

    // Wait for the initial getEntry fetch to settle
    await waitFor(() => expect(result.current.loading).toBe(false));

    await act(async () => {
      await result.current.extract();
    });

    const invalidatedKeys = invalidateSpy.mock.calls.map(
      ([arg]) => (arg as { queryKey: unknown[] }).queryKey,
    );
    expect(invalidatedKeys).toEqual(
      expect.arrayContaining([["suggestions"], ["suggestionsCount"]]),
    );
  });

  it("exposes the suggestion count returned by the extract API", async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    const { result } = renderHook(() => useJournal("2026-05-11"), {
      wrapper: ({ children }) => wrapper({ children, queryClient }),
    });

    await waitFor(() => expect(result.current.loading).toBe(false));

    await act(async () => {
      await result.current.extract();
    });

    expect(result.current.extractResult).toEqual({ count: 2 });
  });

  it("allows editing text for a past selected date", async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    const { result } = renderHook(() => useJournal("2026-05-10"), {
      wrapper: ({ children }) => wrapper({ children, queryClient }),
    });

    await waitFor(() => expect(result.current.loading).toBe(false));

    act(() => {
      result.current.handleChange("Backfilled journal entry");
    });

    expect(result.current.text).toBe("Backfilled journal entry");
  });

  it("extracts insights for a past selected date", async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    const { result } = renderHook(() => useJournal("2026-05-10"), {
      wrapper: ({ children }) => wrapper({ children, queryClient }),
    });

    await waitFor(() => expect(result.current.loading).toBe(false));

    await act(async () => {
      await result.current.extract();
    });

    expect(extractEntry).toHaveBeenCalledWith("2026-05-10");
  });
});
