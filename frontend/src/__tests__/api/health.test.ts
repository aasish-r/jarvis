import { describe, expect, it, vi } from "vitest";

const { getMock, postMock, patchMock, putMock } = vi.hoisted(() => ({ getMock: vi.fn(), postMock: vi.fn(), patchMock: vi.fn(), putMock: vi.fn() }));

vi.mock("../../api/client", () => ({ default: { get: getMock, post: postMock, patch: patchMock, put: putMock } }));

import { getHealthTimeline, inviteHealthAccess, listHealthProfiles, putBleedDay, updateHealthAccessRole } from "../../api/health";

describe("health API", () => {
  it("sends the selected profile owner with timeline requests", async () => {
    getMock.mockResolvedValue({ data: [] });

    await getHealthTimeline({ date_from: "2026-09-01", status: "resolved" }, "owner-2");

    expect(getMock).toHaveBeenCalledWith("/health/timeline", { params: { date_from: "2026-09-01", status: "resolved", profile_user_id: "owner-2" } });
  });

  it("preserves profile roles returned by the server", async () => {
    getMock.mockResolvedValue({ data: [{ id: "self-1", name: "Aram", role: "owner", period_role: "none" }, { id: "owner-2", name: "Maya", role: "manager", period_role: "contributor" }] });

    await expect(listHealthProfiles()).resolves.toEqual([{ user_id: "self-1", name: "Aram", role: "owner", period_role: "none" }, { user_id: "owner-2", name: "Maya", role: "manager", period_role: "contributor" }]);
  });

  it("sends period roles and selected profile to access and period APIs", async () => {
    postMock.mockResolvedValue({ data: {} });
    patchMock.mockResolvedValue({ data: {} });
    putMock.mockResolvedValue({ data: {} });
    await inviteHealthAccess("maya@example.com", "viewer", "none");
    await updateHealthAccessRole("grant-1", "manager", "viewer");
    await putBleedDay("2026-09-01", { date: "2026-09-01", flow: "light" }, "owner-2");
    expect(postMock).toHaveBeenCalledWith("/health/access", { email: "maya@example.com", role: "viewer", period_role: "none" });
    expect(patchMock).toHaveBeenCalledWith("/health/access/grant-1", { role: "manager", period_role: "viewer" });
    expect(putMock).toHaveBeenCalledWith("/health/period/2026-09-01", { date: "2026-09-01", flow: "light" }, { params: { profile_user_id: "owner-2" } });
  });

  it("omits an unspecified period role", async () => {
    patchMock.mockResolvedValue({ data: {} });

    await updateHealthAccessRole("grant-1", "manager");

    expect(patchMock).toHaveBeenCalledWith("/health/access/grant-1", { role: "manager" });
  });
});
