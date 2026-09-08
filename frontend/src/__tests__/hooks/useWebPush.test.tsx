import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const subscribeMock = vi.fn();
const getSubscriptionMock = vi.fn();
const requestPermission = vi.fn();
const apiMocks = vi.hoisted(() => ({
  enrollChannel: vi.fn().mockResolvedValue({ id: "c1" }),
  getVapidPublicKey: vi.fn().mockResolvedValue({ public_key: "AQIDBA" }),
}));

vi.mock("../../api/notifications", () => apiMocks);

import { useWebPush } from "../../hooks/useWebPush";

function wrap(queryClient: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
}

beforeEach(() => {
  subscribeMock.mockReset();
  getSubscriptionMock.mockReset();
  requestPermission.mockReset();
  apiMocks.enrollChannel.mockClear();
  apiMocks.getVapidPublicKey.mockClear();

  subscribeMock.mockResolvedValue({
    endpoint: "https://fcm/p/abc",
    keys: { p256dh: "p", auth: "a" },
    toJSON: () => ({
      endpoint: "https://fcm/p/abc",
      keys: { p256dh: "p", auth: "a" },
    }),
  });
  getSubscriptionMock.mockResolvedValue(null);
  requestPermission.mockResolvedValue("granted");

  Object.defineProperty(globalThis, "Notification", {
    configurable: true,
    value: { permission: "default", requestPermission },
  });
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: {
      ready: Promise.resolve({
        pushManager: {
          getSubscription: getSubscriptionMock,
          subscribe: subscribeMock,
        },
      }),
    },
  });
});

describe("useWebPush", () => {
  it("enrolls after the user grants permission", async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { result } = renderHook(() => useWebPush(), {
      wrapper: wrap(queryClient),
    });

    await act(async () => {
      await result.current.enable();
    });

    expect(requestPermission).toHaveBeenCalled();
    expect(subscribeMock).toHaveBeenCalled();
    expect(apiMocks.enrollChannel).toHaveBeenCalled();
  });

  it("does not subscribe when permission is denied", async () => {
    requestPermission.mockResolvedValueOnce("denied");
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { result } = renderHook(() => useWebPush(), {
      wrapper: wrap(queryClient),
    });

    await act(async () => {
      await result.current.enable();
    });

    expect(subscribeMock).not.toHaveBeenCalled();
    expect(result.current.status).toBe("denied");
  });

  it("replaces a cached push subscription before enrolling", async () => {
    const unsubscribe = vi.fn().mockResolvedValue(true);
    getSubscriptionMock.mockResolvedValueOnce({ unsubscribe });
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { result } = renderHook(() => useWebPush(), {
      wrapper: wrap(queryClient),
    });

    await act(async () => {
      await result.current.enable();
    });

    expect(unsubscribe).toHaveBeenCalledOnce();
    expect(unsubscribe.mock.invocationCallOrder[0]).toBeLessThan(
      subscribeMock.mock.invocationCallOrder[0],
    );
  });
});
