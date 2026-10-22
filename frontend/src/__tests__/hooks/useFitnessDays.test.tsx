import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/fitness", () => ({
  getFitnessDays: vi.fn(async () => ({ days: ["2026-09-14", "2026-09-16"] })),
}));

import { getFitnessDays } from "../../api/fitness";
import { useFitnessDays } from "../../hooks/useFitnessDays";

function wrapper(qc: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
}

describe("useFitnessDays", () => {
  it("requests the given range and returns the days", async () => {
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { result } = renderHook(
      () => useFitnessDays("2026-09-14", "2026-09-20"),
      { wrapper: wrapper(qc) },
    );
    await waitFor(() => expect(result.current.data?.days).toHaveLength(2));
    expect(getFitnessDays).toHaveBeenCalledWith("2026-09-14", "2026-09-20");
    expect(result.current.data?.days).toContain("2026-09-16");
  });
});
