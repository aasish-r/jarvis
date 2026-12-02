import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  profile: undefined as unknown,
  memories: { total: 0, enabled: true, loading: false, isError: false },
  settings: null as unknown,
  gcal: { data: undefined as unknown },
  wellbeing: {
    webDomains: [] as unknown[],
    androidApps: [] as unknown[],
    domainsLoading: false,
  },
  channels: [] as unknown[],
}));

vi.mock("../../../hooks/useProfile", () => ({
  useProfile: () => ({ profile: mocks.profile }),
}));
vi.mock("../../../hooks/useMemories", () => ({
  useMemories: () => mocks.memories,
}));
vi.mock("../../../hooks/useSettings", () => ({
  useSettings: () => ({ settings: mocks.settings }),
}));
vi.mock("../../../hooks/useGCalConnection", () => ({
  useGCalConnection: () => mocks.gcal,
}));
vi.mock("../../../hooks/useWellbeingPanel", () => ({
  useWellbeingPanel: () => mocks.wellbeing,
}));
vi.mock("../../../api/notifications", () => ({
  listChannels: () => Promise.resolve(mocks.channels),
}));

import { useSettingsSectionStates } from "../../../hooks/useSettingsSectionStates";

function wrapper({ children }: { children: ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("useSettingsSectionStates", () => {
  it("fills every line from loaded data", async () => {
    mocks.profile = { is_complete: true };
    mocks.memories = {
      total: 4,
      enabled: false,
      loading: false,
      isError: false,
    };
    mocks.settings = {
      push_level: 3,
      coach_methods: { a: true, b: true, c: false, d: false, e: true },
    };
    mocks.gcal = { data: { status: "active", email: "me@example.com" } };
    mocks.wellbeing = {
      webDomains: [1, 2],
      androidApps: [3],
      domainsLoading: false,
    };
    mocks.channels = [{ id: "1", kind: "web_push" }];

    const { result } = renderHook(() => useSettingsSectionStates(), {
      wrapper,
    });
    await waitFor(() => expect(result.current.notifications).toBe("Push on"));
    expect(result.current).toEqual({
      you: "Profile set up",
      memory: "4 things · Learning off",
      coach: "3 of 5 methods · Balanced",
      notifications: "Push on",
      connections: "me@example.com",
      wellbeing: "Tracking 3",
    });
  });

  it("shows nothing for data that has not loaded, and the not-set-up states", async () => {
    mocks.profile = { is_complete: false };
    mocks.memories = { total: 0, enabled: true, loading: true, isError: false };
    mocks.settings = null;
    mocks.gcal = { data: { status: "disconnected", email: null } };
    mocks.wellbeing = { webDomains: [], androidApps: [], domainsLoading: true };
    mocks.channels = [];

    const { result } = renderHook(() => useSettingsSectionStates(), {
      wrapper,
    });
    await waitFor(() => expect(result.current.notifications).toBe("Push off"));
    expect(result.current).toEqual({
      you: "Not set up",
      notifications: "Push off",
      connections: "Not connected",
    });
  });
});
