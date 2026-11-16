import { describe, expect, it, vi } from "vitest";

const { getMock, postMock } = vi.hoisted(() => ({
  getMock: vi.fn(),
  postMock: vi.fn(),
}));

vi.mock("../../api/client", () => ({
  default: { get: getMock, post: postMock },
}));

import {
  applyPayeeRule,
  fetchGmailConnection,
  listTransactions,
} from "../../api/finance";

function notFound() {
  return Object.assign(new Error("Not found"), { response: { status: 404 } });
}

describe("finance API", () => {
  it("sends several directions as one comma list and drops unset filters", async () => {
    getMock.mockResolvedValue({ data: { transactions: [] } });

    await listTransactions({
      month: "2026-11",
      direction: ["expense", "refund"],
      head_id: "none",
      tag: undefined,
    });

    expect(getMock).toHaveBeenCalledWith("/finance/transactions", {
      params: {
        month: "2026-11",
        direction: "expense,refund",
        head_id: "none",
      },
    });
  });

  it("treats a 404 from a not-yet-shipped seam as absent, not an error", async () => {
    getMock.mockRejectedValue(notFound());
    await expect(fetchGmailConnection()).resolves.toBeNull();

    postMock.mockRejectedValue(notFound());
    // A 404 on the rule request means the row is gone: an error, not "absent".
    await expect(applyPayeeRule("t-1")).rejects.toBeTruthy();

    getMock.mockRejectedValue(
      Object.assign(new Error("boom"), { response: { status: 500 } }),
    );
    await expect(fetchGmailConnection()).rejects.toThrow("boom");
  });
});
