import { beforeEach, describe, expect, it, vi } from "vitest";

const http = vi.hoisted(() => ({
  post: vi.fn(),
  patch: vi.fn(),
  get: vi.fn(),
  delete: vi.fn(),
}));
vi.mock("../../api/client", () => ({ default: http }));

import {
  createSessionFeedback,
  deleteSessionFeedback,
  getSessionFeedback,
  markSessionDone,
  updateSessionFeedback,
} from "../../api/sessionFeedback";

describe("session feedback api (#575: one completion path, one feedback path)", () => {
  beforeEach(() => vi.clearAllMocks());

  it("marks a block done through POST /planner/slots/{id}/complete and returns its slot", async () => {
    http.post.mockResolvedValue({
      data: { slot: { id: "b1", status: "done" } },
    });
    await expect(markSessionDone("b1")).resolves.toEqual({
      id: "b1",
      status: "done",
    });
    expect(http.post).toHaveBeenCalledWith("/planner/slots/b1/complete");
  });

  it("reads and writes feedback under /planner/slots/{id}/feedback", async () => {
    http.post.mockResolvedValue({ data: {} });
    http.patch.mockResolvedValue({ data: {} });
    http.get.mockResolvedValue({ data: {} });
    http.delete.mockResolvedValue({});
    const body = { focus_rating: 4, work_rating: 3, note: null };
    await createSessionFeedback("b1", body);
    await updateSessionFeedback("b1", { note: "x" });
    await getSessionFeedback("b1");
    await deleteSessionFeedback("b1");
    expect(http.post).toHaveBeenCalledWith("/planner/slots/b1/feedback", body);
    expect(http.patch).toHaveBeenCalledWith("/planner/slots/b1/feedback", {
      note: "x",
    });
    expect(http.get).toHaveBeenCalledWith("/planner/slots/b1/feedback");
    expect(http.delete).toHaveBeenCalledWith("/planner/slots/b1/feedback");
  });
});
