import { describe, expect, it, vi } from "vitest";

const { getMock, postMock } = vi.hoisted(() => ({
  getMock: vi.fn(),
  postMock: vi.fn(),
}));

vi.mock("../../api/client", () => ({
  default: { get: getMock, post: postMock },
  awaitReconciled: async (response: { data: unknown }) => response.data,
}));

import { listQuotas, logQuota } from "../../api/tasks";

describe("tasks API quota routes", () => {
  it("logs a completion on the series route with an optional local day", async () => {
    postMock.mockResolvedValue({ data: { id: "task-1" } });

    await expect(logQuota("series-1")).resolves.toEqual({ id: "task-1" });
    expect(postMock).toHaveBeenCalledWith("/tasks/series/series-1/log", {});

    await logQuota("series-1", "2026-10-26");
    expect(postMock).toHaveBeenLastCalledWith("/tasks/series/series-1/log", {
      date: "2026-10-26",
    });
  });

  it("reads the active quota cards for a local day", async () => {
    getMock.mockResolvedValue({ data: [] });

    await expect(listQuotas("2026-10-26")).resolves.toEqual([]);
    expect(getMock).toHaveBeenCalledWith("/tasks/quotas", {
      params: { date: "2026-10-26" },
    });

    await listQuotas();
    expect(getMock).toHaveBeenLastCalledWith("/tasks/quotas", {
      params: undefined,
    });
  });
});
