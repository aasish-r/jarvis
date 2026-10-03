import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/gcal", () => ({
  getConnection: vi.fn(),
}));

import { getConnection, type GCalConnection } from "../api/gcal";
import { useGCalConnection } from "../hooks/useGCalConnection";
import { queryKeys } from "../lib/queryKeys";

function makeWrapper(client: QueryClient) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
  };
}

describe("useGCalConnection", () => {
  beforeEach(() => {
    vi.mocked(getConnection).mockReset();
  });

  it("returns the connection shape from api/gcal.getConnection", async () => {
    const data: GCalConnection = {
      status: "active",
      email: "alex@example.com",
      connected_at: "2026-05-22T10:00:00Z",
      last_pinged_at: "2026-05-22T11:00:00Z",
    };
    vi.mocked(getConnection).mockResolvedValue(data);
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { result } = renderHook(() => useGCalConnection(), {
      wrapper: makeWrapper(qc),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toEqual(data);
  });

  it("uses queryKey ['gcal','connection'] with staleTime 30000, refetchInterval 60000, refetchOnWindowFocus true", async () => {
    vi.mocked(getConnection).mockResolvedValue({
      status: "disconnected",
      email: null,
      connected_at: null,
      last_pinged_at: null,
    });
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    renderHook(() => useGCalConnection(), { wrapper: makeWrapper(qc) });

    await waitFor(() => {
      const cache = qc
        .getQueryCache()
        .find({ queryKey: queryKeys.gcal.connection() });
      expect(cache).toBeDefined();
    });
    const cache = qc
      .getQueryCache()
      .find({ queryKey: queryKeys.gcal.connection() });
    // The options used at observe time live on observers
    const observers = cache?.observers ?? [];
    expect(observers.length).toBeGreaterThan(0);
    const opts = observers[0].options;
    expect(opts.staleTime).toBe(30_000);
    expect(opts.refetchInterval).toBe(60_000);
    expect(opts.refetchOnWindowFocus).toBe(true);
  });

  it("exposes status='reauth_required' so consumers can drive banner gating", async () => {
    vi.mocked(getConnection).mockResolvedValue({
      status: "reauth_required",
      email: "alex@example.com",
      connected_at: "2026-05-22T10:00:00Z",
      last_pinged_at: null,
    });
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { result } = renderHook(() => useGCalConnection(), {
      wrapper: makeWrapper(qc),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.status).toBe("reauth_required");
  });
});
