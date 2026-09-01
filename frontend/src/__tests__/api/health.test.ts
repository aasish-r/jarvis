import { describe, expect, it, vi } from "vitest";

const { getMock } = vi.hoisted(() => ({ getMock: vi.fn() }));

vi.mock("../../api/client", () => ({ default: { get: getMock } }));

import { getHealthTimeline, listHealthProfiles } from "../../api/health";

describe("health API", () => {
  it("sends the selected profile owner with timeline requests", async () => {
    getMock.mockResolvedValue({ data: [] });

    await getHealthTimeline({ date_from: "2026-09-01" }, "owner-2");

    expect(getMock).toHaveBeenCalledWith("/health/timeline", { params: { date_from: "2026-09-01", profile_user_id: "owner-2" } });
  });

  it("preserves profile roles returned by the server", async () => {
    getMock.mockResolvedValue({ data: [{ id: "self-1", name: "Aram", role: "owner" }, { id: "owner-2", name: "Maya", role: "manager" }] });

    await expect(listHealthProfiles()).resolves.toEqual([{ user_id: "self-1", name: "Aram", role: "owner" }, { user_id: "owner-2", name: "Maya", role: "manager" }]);
  });
});
