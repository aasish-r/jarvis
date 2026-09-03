import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/fitness", () => ({
  postCapture: vi.fn(async () => ({
    input_source_id: "src-1",
    suggestions: [
      {
        id: "sug-1",
        type: "meal",
        body_text: "paneer bhurji",
        parsed_data: { ingredients: [] },
        goal_id: null,
        goal_name: null,
        input_source_id: "src-1",
        created_at: "2026-05-11T13:00:00Z",
      },
    ],
    saved: [],
    resolution_issues: [],
  })),
}));

import { useCapture } from "../../hooks/useCapture";

function wrap(qc: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
}

describe("useCapture", () => {
  it("returns suggestions on success and invalidates dashboard", async () => {
    const qc = new QueryClient({
      defaultOptions: { mutations: { retry: false } },
    });
    const spy = vi.spyOn(qc, "invalidateQueries");
    const { result } = renderHook(() => useCapture(), { wrapper: wrap(qc) });
    await act(async () => {
      await result.current.mutateAsync({
        text: "paneer bhurji with 200g paneer",
        source_type: "fitness_page",
      });
    });
    await waitFor(() =>
      expect(result.current.data?.suggestions.length).toBe(1),
    );
    expect(
      spy.mock.calls.some(
        ([arg]) => (arg as { queryKey: unknown[] }).queryKey[0] === "fitness",
      ),
    ).toBe(true);
  });
});
