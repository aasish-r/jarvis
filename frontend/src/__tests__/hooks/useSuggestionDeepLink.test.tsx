import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { startMock, effectsMock } = vi.hoisted(() => ({
  startMock: vi.fn(),
  effectsMock: vi.fn(),
}));
vi.mock("../../components/useConversationSpine", () => ({
  useConversationSpine: () => ({ startSuggestionReview: startMock }),
}));
vi.mock("../../lib/effects", () => ({
  applyEffects: (...args: unknown[]) => effectsMock(...args),
}));

import { useSuggestionDeepLink } from "../../hooks/useSuggestionDeepLink";

function setup(url: string, onOpen = vi.fn()) {
  const client = new QueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>{children}</MemoryRouter>
    </QueryClientProvider>
  );
  const view = renderHook(
    () => {
      useSuggestionDeepLink(onOpen);
      return useLocation();
    },
    { wrapper },
  );
  return { ...view, onOpen };
}

describe("useSuggestionDeepLink", () => {
  beforeEach(() => {
    startMock.mockReset();
    effectsMock.mockReset();
  });

  it("opens the renewal item's review, reveals the conversation and strips the param", async () => {
    startMock.mockResolvedValue({});
    const { result, onOpen } = setup("/?suggestion=renewal-1&x=1");

    await waitFor(() => expect(onOpen).toHaveBeenCalledTimes(1));
    expect(startMock).toHaveBeenCalledWith("renewal-1");
    expect(result.current.pathname).toBe("/");
    expect(result.current.search).toBe("?x=1");
    expect(effectsMock).not.toHaveBeenCalled();
  });

  it("fails quietly on a stale item and just refreshes the bell", async () => {
    startMock.mockRejectedValue(new Error("409"));
    const { result, onOpen } = setup("/?suggestion=stale-1");

    await waitFor(() => expect(effectsMock).toHaveBeenCalledTimes(1));
    expect(effectsMock.mock.calls[0][1]).toEqual([{ resource: "suggestions" }]);
    expect(onOpen).not.toHaveBeenCalled();
    expect(result.current.search).toBe("");
  });

  it("does nothing without the param", () => {
    setup("/");
    expect(startMock).not.toHaveBeenCalled();
  });
});
