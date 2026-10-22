import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

const { dismissMock, listInboxMock } = vi.hoisted(() => ({
  dismissMock: vi.fn(),
  listInboxMock: vi.fn(),
}));
vi.mock("../../api/notifications", () => ({
  dismiss: (...args: unknown[]) => dismissMock(...args),
  listInbox: (...args: unknown[]) => listInboxMock(...args),
  markRead: vi.fn(),
}));

import { useNotificationInbox } from "../../hooks/useNotificationInbox";

function wrapper(client: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
}

function inbox() {
  return [
    {
      id: "weekly-1",
      kind: "weekly_reflection_ready",
      title: "Weekly reflection",
      body: "Ready",
      deep_link: null,
      created_at: "2026-08-24T00:00:00Z",
      read_at: null,
    },
  ];
}

describe("useNotificationInbox", () => {
  it("removes a dismissed notification immediately and restores it if the request fails", async () => {
    let reject!: (error: Error) => void;
    dismissMock.mockImplementationOnce(
      () =>
        new Promise((_, fail) => {
          reject = fail;
        }),
    );
    listInboxMock.mockResolvedValue(inbox());
    const client = new QueryClient({
      defaultOptions: {
        queries: { retry: false },
        mutations: { retry: false },
      },
    });
    client.setQueryData(["notificationInbox"], inbox());
    const { result } = renderHook(() => useNotificationInbox(), {
      wrapper: wrapper(client),
    });

    act(() => {
      void result.current.dismiss("weekly-1").catch(() => {});
    });
    await waitFor(() =>
      expect(client.getQueryData(["notificationInbox"])).toEqual([]),
    );

    await act(async () => {
      reject(new Error("offline"));
    });
    await waitFor(() =>
      expect(client.getQueryData(["notificationInbox"])).toEqual(inbox()),
    );
  });
});
