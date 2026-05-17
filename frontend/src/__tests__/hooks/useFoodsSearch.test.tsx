import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const searchMock = vi.fn(async () => ({ items: [] }));
vi.mock("../../api/foods", () => ({
  searchFoods: (...a: unknown[]) => searchMock(...(a as [])),
}));

import { useFoodsSearch } from "../../hooks/useFoodsSearch";

function wrap(qc: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
}

describe("useFoodsSearch", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    searchMock.mockClear();
  });
  afterEach(() => vi.useRealTimers());

  it("debounces consecutive query changes", async () => {
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { rerender } = renderHook(({ q }) => useFoodsSearch(q), {
      wrapper: wrap(qc),
      initialProps: { q: "p" },
    });
    rerender({ q: "pa" });
    rerender({ q: "pan" });
    rerender({ q: "paneer" });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(250);
    });
    expect(searchMock).toHaveBeenCalledTimes(1);
    expect(searchMock).toHaveBeenLastCalledWith("paneer", 10);
  });

  it("does not fire for empty query", async () => {
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    renderHook(() => useFoodsSearch(""), { wrapper: wrap(qc) });
    act(() => vi.advanceTimersByTime(500));
    expect(searchMock).not.toHaveBeenCalled();
  });
});
