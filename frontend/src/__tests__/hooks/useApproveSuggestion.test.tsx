import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

const approveMock = vi.fn();
vi.mock("../../api/suggestions", () => ({
  approveSuggestion: (...args: unknown[]) => approveMock(...args),
}));

import { useApproveSuggestion } from "../../hooks/useApproveSuggestion";

function wrap(qc: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
}

function makeQc() {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  qc.setQueryData(["fitness", "dashboard", "2026-05-11"], {
    date: "2026-05-11",
    weight: null,
    kcal: {
      consumed: 1000,
      target: 2100,
      deficit_today: 1100,
      deficit_week_cum: 0,
      deficit_week_needed: 3500,
      protein_g: 50,
      carbs_g: 0,
      fat_g: 0,
      fiber_g: 0,
    },
    workout: null,
    cheat_budget: {
      meals_used: 0,
      meals_limit: 2,
      workouts_skipped_used: 0,
      workouts_skipped_limit: 1,
      week_start: "2026-05-11",
    },
    meals: [],
  });
  return qc;
}

describe("useApproveSuggestion", () => {
  it("optimistically increments kcal.consumed then commits on success", async () => {
    approveMock.mockResolvedValueOnce({ approved: true });
    const qc = makeQc();
    const { result } = renderHook(() => useApproveSuggestion("2026-05-11"), {
      wrapper: wrap(qc),
    });
    await act(async () => {
      await result.current.mutateAsync({
        suggestionId: "sug-1",
        optimisticKcalDelta: 480,
      });
    });
    await waitFor(() => {
      const cached = qc.getQueryData<{ kcal: { consumed: number } }>([
        "fitness",
        "dashboard",
        "2026-05-11",
      ]);
      expect(cached?.kcal.consumed).toBeGreaterThanOrEqual(1480);
    });
  });

  it("rolls back optimistic update on failure", async () => {
    approveMock.mockRejectedValueOnce(new Error("boom"));
    const qc = makeQc();
    const { result } = renderHook(() => useApproveSuggestion("2026-05-11"), {
      wrapper: wrap(qc),
    });
    await act(async () => {
      await result.current
        .mutateAsync({ suggestionId: "sug-1", optimisticKcalDelta: 480 })
        .catch(() => {});
    });
    const cached = qc.getQueryData<{ kcal: { consumed: number } }>([
      "fitness",
      "dashboard",
      "2026-05-11",
    ]);
    expect(cached?.kcal.consumed).toBe(1000);
  });
});
