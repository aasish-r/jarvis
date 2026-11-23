import { describe, expect, it } from "vitest";
import {
  accountLabel,
  familyFlowFrom,
  feedAmount,
  flattenFeed,
  groupByDay,
  payeeOf,
  shareParts,
  transactionUpdateFrom,
} from "../../components/finance/ledger";
import type { FinanceTransaction } from "../../types/finance";

function row(overrides: Partial<FinanceTransaction> = {}): FinanceTransaction {
  return {
    id: "t-1",
    occurred_on: "2026-11-16",
    amount_minor: 600000,
    my_share_minor: 200000,
    currency: "INR",
    direction: "expense",
    one_off: false,
    cashback: false,
    head_id: "h-dining",
    head_name: "Dining",
    account_id: null,
    account_name: null,
    merchant: "TOIT",
    note: null,
    task_id: null,
    source: "gmail",
    status: "needs_review",
    title: "Dinner at Toit",
    tags: ["friends"],
    counterparty: "Toit",
    counter_account_id: null,
    place: null,
    review_question: "Was this a split dinner?",
    review_options: [{ label: "Yes", patch: { one_off: false } }],
    user_edited: false,
    evidence_count: 2,
    created_at: "2026-11-16T09:00:00Z",
    updated_at: "2026-11-16T09:00:00Z",
    ...overrides,
  };
}

describe("feedAmount", () => {
  it("signs spending by My share and credits with a plus", () => {
    expect(feedAmount(row())).toEqual({ text: "−₹2,000", tone: "spend" });
    expect(feedAmount(row({ direction: "refund" }))).toEqual({
      text: "+₹2,000",
      tone: "credit",
    });
    expect(feedAmount(row({ direction: "income" }))).toEqual({
      text: "+₹6,000",
      tone: "credit",
    });
  });

  it("gives investments and own-account moves no sign", () => {
    expect(feedAmount(row({ direction: "investment" }))).toEqual({
      text: "₹6,000",
      tone: "invested",
    });
    expect(feedAmount(row({ direction: "transfer" }))).toEqual({
      text: "₹6,000",
      tone: "moved",
    });
  });
});

describe("groupByDay and flattenFeed", () => {
  it("groups consecutive rows by day in server order", () => {
    const days = groupByDay([
      row({ id: "a", occurred_on: "2026-11-16" }),
      row({ id: "b", occurred_on: "2026-11-16" }),
      row({ id: "c", occurred_on: "2026-11-15" }),
    ]);
    expect(days.map((day) => [day.date, day.rows.map((r) => r.id)])).toEqual([
      ["2026-11-16", ["a", "b"]],
      ["2026-11-15", ["c"]],
    ]);
  });

  it("keeps each row once across pages", () => {
    const rows = flattenFeed([
      { transactions: [row({ id: "a" }), row({ id: "b" })] },
      { transactions: [row({ id: "b" }), row({ id: "c" })] },
    ]);
    expect(rows.map((r) => r.id)).toEqual(["a", "b", "c"]);
  });
});

describe("transactionUpdateFrom", () => {
  it("restores the split, tags and the review it answered", () => {
    expect(transactionUpdateFrom(row())).toMatchObject({
      amount_minor: 600000,
      my_share_minor: 200000,
      direction: "expense",
      tags: ["friends"],
      status: "needs_review",
      review_question: "Was this a split dinner?",
      review_options: [{ label: "Yes", patch: { one_off: false } }],
    });
  });
});

describe("labels", () => {
  it("names an account with its last four and a row by its payee", () => {
    expect(accountLabel({ name: "HDFC", last4: "2210" })).toBe("HDFC ••2210");
    expect(accountLabel({ name: "Cash", last4: null })).toBe("Cash");
    expect(payeeOf(row())).toBe("Toit");
    expect(payeeOf(row({ counterparty: null }))).toBe("TOIT");
    expect(payeeOf(row({ counterparty: " ", merchant: null }))).toBeNull();
  });

  it("doesn't repeat last four digits the name already carries", () => {
    expect(accountLabel({ name: "HDFC Bank ••9556", last4: "9556" })).toBe(
      "HDFC Bank ••9556",
    );
    // A shorter run in the name still counts ("••947" for last4 0947).
    expect(
      accountLabel({ name: "ICICI Amazon Pay card ••947", last4: "0947" }),
    ).toBe("ICICI Amazon Pay card ••947");
    expect(accountLabel({ name: "Card x0947", last4: "0947" })).toBe(
      "Card x0947",
    );
    // Other digits in the name don't suppress the suffix.
    expect(accountLabel({ name: "HDFC 2026", last4: "9556" })).toBe(
      "HDFC 2026 ••9556",
    );
    expect(accountLabel({ name: "Plan 9", last4: "0009" })).toBe(
      "Plan 9 ••0009",
    );
  });
});

describe("family money", () => {
  it("keeps the side of the type it replaces, leaving a transfer to the server", () => {
    expect(familyFlowFrom("expense")).toBe("out");
    expect(familyFlowFrom("investment")).toBe("out");
    expect(familyFlowFrom("income")).toBe("in");
    expect(familyFlowFrom("refund")).toBe("in");
    expect(familyFlowFrom("transfer")).toBeNull();
    expect(familyFlowFrom("family", "in")).toBe("in");
  });

  it("signs the amount by its side and restores the side on undo", () => {
    const received = row({
      direction: "family",
      flow: "in",
      my_share_minor: 600000,
    });
    expect(feedAmount(received)).toEqual({ text: "+₹6,000", tone: "family" });
    expect(feedAmount({ ...received, flow: "out" }).text).not.toContain("+");
    expect(transactionUpdateFrom(received)).toMatchObject({
      direction: "family",
      flow: "in",
    });
    expect(transactionUpdateFrom(row())).not.toHaveProperty("flow");
  });
});

describe("feedAmount and shareParts by My share", () => {
  it("S4: a ₹0 share is the unsigned total, muted, 'Not yours'", () => {
    const r = row({ my_share_minor: 0, note: "for dad\nhe pays back" });
    expect(feedAmount(r)).toEqual({ text: "₹6,000", tone: "unshared" });
    expect(shareParts(r)).toEqual(["Not yours", "for dad"]);
    expect(shareParts(row({ my_share_minor: 0 }))).toEqual(["Not yours"]);
  });

  it("S5: a partial share keeps −My share and reads 'of total'", () => {
    const r = row({ note: "split with Ravi" });
    expect(feedAmount(r)).toEqual({ text: "−₹2,000", tone: "spend" });
    expect(shareParts(r)).toEqual(["of ₹6,000", "split with Ravi"]);
  });

  it("S6: a full share is unchanged and hides the Comment", () => {
    const r = row({ my_share_minor: 600000, note: "lunch" });
    expect(feedAmount(r)).toEqual({ text: "−₹6,000", tone: "spend" });
    expect(shareParts(r)).toEqual([]);
  });

  it("shows the first non-empty line of the Comment", () => {
    const r = row({ my_share_minor: 0, note: "\n  \nfor dad\nlater" });
    expect(shareParts(r)).toEqual(["Not yours", "for dad"]);
  });

  it("leaves other directions alone", () => {
    const r = row({ direction: "income", my_share_minor: 0, note: "x" });
    expect(feedAmount(r).text).toBe("+₹6,000");
    expect(shareParts(r)).toEqual([]);
  });
});
