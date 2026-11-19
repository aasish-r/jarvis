import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { FinanceRenewalPayload } from "../../types/finance";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../../viewComponents/ViewActionsContext";
import { ViewComponentHost } from "../../viewComponents/ViewComponentHost";
import { getViewComponent } from "../../viewComponents/registry";
import "../../viewComponents";

function payload(
  over: Partial<FinanceRenewalPayload> = {},
): FinanceRenewalPayload {
  return {
    bill: {
      id: "b-prime",
      name: "Prime",
      amount_minor: 149900,
      recurrence: "yearly",
      is_active: true,
      renewal_prompt: "on",
      account_id: null,
    },
    cycle: "2026-11-25",
    days_until: 6,
    value: {
      paid_minor: 149900,
      saved_minor: 20000,
      earned_minor: 0,
      got_back_minor: 20000,
      net_minor: -129900,
      last_used_on: "2026-11-02",
    },
    payments: [{ id: "p1", occurred_on: "2026-11-02", amount_minor: 149900 }],
    options: [
      { answer: "keep", label: "Keep" },
      { answer: "cancel", label: "Cancel" },
      { answer: "not_now", label: "Not now" },
      { answer: "never", label: "Don't raise again" },
    ],
    answered: false,
    answer: null,
    ...over,
  };
}

function renderView(
  viewPayload: FinanceRenewalPayload = payload(),
  invokeAction: ViewActions["invokeAction"] = vi.fn(async () => ({
    status: "executed",
  })),
) {
  const actions: ViewActions = {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  };
  render(
    <ViewActionsProvider value={actions}>
      <ViewComponentHost componentId="finance.renewal" payload={viewPayload} />
    </ViewActionsProvider>,
  );
  return invokeAction;
}

describe("finance.renewal View Component", () => {
  it("is registered for the Pane with the answer action on the panel tap", () => {
    const def = getViewComponent("finance.renewal");
    expect(def?.form).toBe("pane");
    expect(def?.actions?.answer?.capability).toBe("finance.answer_renewal");
  });

  it("shows the Bill, its renewal date, the value ledger and the payments", () => {
    renderView();
    const view = screen.getByTestId("finance-renewal-view");

    expect(view).toHaveTextContent("Worth renewing?");
    expect(view).toHaveTextContent("Prime");
    expect(view).toHaveTextContent("₹1,499");
    expect(view).toHaveTextContent("Renews 25 Nov · Yearly");
    const value = screen.getByTestId("finance-renewal-value");
    expect(value).toHaveTextContent("Paid ₹1,499");
    expect(value).toHaveTextContent("Got back ₹200");
    expect(value).toHaveTextContent("2 Nov");
  });

  it.each([
    ["Keep", "keep"],
    ["Cancel", "cancel"],
    ["Not now", "not_now"],
    ["Don't raise again", "never"],
  ])("sends %s through the answer action", async (label, answer) => {
    const invoke = renderView();

    fireEvent.click(screen.getByRole("button", { name: label }));

    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("finance.renewal", "answer", {
        bill_id: "b-prime",
        cycle: "2026-11-25",
        answer,
      }),
    );
  });

  it("settles after Cancel with the reminder to cancel with the provider", () => {
    renderView(payload({ answered: true, answer: "cancel", options: [] }));

    const view = screen.getByTestId("finance-renewal-view");
    expect(view).toHaveTextContent("Answered");
    expect(view).toHaveTextContent("cancel with the provider");
    expect(screen.queryByRole("button", { name: "Keep" })).toBeNull();
  });

  it("says so when the answer did not save", async () => {
    renderView(
      payload(),
      vi.fn(async () => {
        throw new Error("nope");
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Keep" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "That answer didn't save",
    );
  });
});
