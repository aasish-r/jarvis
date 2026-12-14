import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import type { HealthDay } from "../../types/healthPage";

const mocks = vi.hoisted(() => ({
  profileUserId: undefined as string | undefined,
  getHealthDay: vi.fn(),
}));

vi.mock("../../hooks/useHealthApi", () => ({
  useHealthApi: () => ({ profileUserId: mocks.profileUserId }),
}));
vi.mock("../../api/healthPage", () => ({
  getHealthDay: mocks.getHealthDay,
}));

import { useHealthDay } from "../../hooks/useHealthDay";

function healthDay(ownerId: string, date: string): HealthDay {
  return {
    owner_id: ownerId,
    date,
    today: "2026-12-14",
    week: [],
    kinds: [],
    kcal: null,
    protein_g: null,
    sleep_minutes: null,
    steps: null,
    weight_kg: null,
    episodes: [],
    cycle_line: null,
  };
}

function wrapper() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
}

describe("useHealthDay (#581)", () => {
  it("keeps the previous day on screen while the next day of the same record loads", async () => {
    mocks.profileUserId = undefined;
    mocks.getHealthDay.mockResolvedValueOnce(healthDay("me", "2026-12-14"));
    const { result, rerender } = renderHook(
      ({ day }: { day: string | undefined }) => useHealthDay(day),
      {
        wrapper: wrapper(),
        initialProps: { day: undefined as string | undefined },
      },
    );
    await waitFor(() => expect(result.current.data?.owner_id).toBe("me"));

    mocks.getHealthDay.mockReturnValueOnce(new Promise(() => {}));
    rerender({ day: "2026-12-12" });

    expect(result.current.isPlaceholderData).toBe(true);
    expect(result.current.data?.date).toBe("2026-12-14");
  });

  it("never shows one person's day under another profile", async () => {
    mocks.profileUserId = undefined;
    mocks.getHealthDay.mockResolvedValueOnce(healthDay("me", "2026-12-14"));
    const { result, rerender } = renderHook(() => useHealthDay(undefined), {
      wrapper: wrapper(),
    });
    await waitFor(() => expect(result.current.data?.owner_id).toBe("me"));

    mocks.profileUserId = "mum";
    mocks.getHealthDay.mockReturnValueOnce(new Promise(() => {}));
    rerender();

    expect(result.current.data).toBeUndefined();
  });
});
