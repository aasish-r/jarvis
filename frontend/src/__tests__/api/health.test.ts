import { describe, expect, it, vi } from "vitest";

const { getMock, postMock, patchMock, putMock } = vi.hoisted(() => ({
  getMock: vi.fn(),
  postMock: vi.fn(),
  patchMock: vi.fn(),
  putMock: vi.fn(),
}));

vi.mock("../../api/client", () => ({
  default: { get: getMock, post: postMock, patch: patchMock, put: putMock },
  awaitReconciled: async (response: { data: unknown }) => response.data,
}));

import {
  getHealthConnectRail,
  getHealthTimeline,
  inviteHealthAccess,
  listHealthProfiles,
  updateHealthAccessRole,
} from "../../api/health";

describe("health API", () => {
  it("sends the selected profile owner with timeline requests", async () => {
    getMock.mockResolvedValue({ data: [] });

    await getHealthTimeline(
      { date_from: "2026-09-01", status: "resolved" },
      "owner-2",
    );

    expect(getMock).toHaveBeenCalledWith("/health/timeline", {
      params: {
        date_from: "2026-09-01",
        status: "resolved",
        profile_user_id: "owner-2",
      },
    });
  });

  it("preserves profile roles returned by the server", async () => {
    getMock.mockResolvedValue({
      data: [
        { id: "self-1", name: "Aram", role: "owner", period_role: "none" },
        {
          id: "owner-2",
          name: "Maya",
          role: "manager",
          period_role: "contributor",
        },
      ],
    });

    await expect(listHealthProfiles()).resolves.toEqual([
      { user_id: "self-1", name: "Aram", role: "owner", period_role: "none" },
      {
        user_id: "owner-2",
        name: "Maya",
        role: "manager",
        period_role: "contributor",
      },
    ]);
  });

  it("sends period roles to access APIs", async () => {
    postMock.mockResolvedValue({ data: {} });
    patchMock.mockResolvedValue({ data: {} });
    await inviteHealthAccess("maya@example.com", "viewer", "none");
    await updateHealthAccessRole("grant-1", "manager", "viewer");
    expect(postMock).toHaveBeenCalledWith("/health/access", {
      email: "maya@example.com",
      role: "viewer",
      period_role: "none",
    });
    expect(patchMock).toHaveBeenCalledWith("/health/access/grant-1", {
      role: "manager",
      period_role: "viewer",
    });
  });

  it("queries the cycle rail for the selected profile and date range", async () => {
    getMock.mockResolvedValue({ data: { recorded: [], estimate: null } });
    await getHealthConnectRail("2026-09-01", "2026-09-04", "owner-2");
    expect(getMock).toHaveBeenCalledWith("/health-connect/rail", {
      params: {
        date_from: "2026-09-01",
        date_to: "2026-09-04",
        profile_user_id: "owner-2",
      },
    });
  });

  it("omits an unspecified period role", async () => {
    patchMock.mockResolvedValue({ data: {} });

    await updateHealthAccessRole("grant-1", "manager");

    expect(patchMock).toHaveBeenCalledWith("/health/access/grant-1", {
      role: "manager",
    });
  });
});
