import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CardNameItem } from "../../components/CardNameItem";
import type { Suggestion } from "../../types/api";

const api = vi.hoisted(() => ({ updateAccount: vi.fn() }));

vi.mock("../../api/finance", async (orig) => ({
  ...(await orig<typeof import("../../api/finance")>()),
  updateAccount: api.updateAccount,
}));

afterEach(() => api.updateAccount.mockReset());

const SUGGESTION: Suggestion = {
  id: "cn-1",
  type: "card_name",
  body_text: "What do you call HDFC Bank Credit Card ••6148?",
  parsed_data: {
    account_id: "a6148",
    name: "HDFC Bank Credit Card ••6148",
    last4: "6148",
    institution: "hdfc",
  },
  goal_id: null,
  goal_name: null,
  input_source_id: null,
  created_at: "2026-05-11T13:00:00Z",
};

function renderItem(onDismiss = vi.fn()) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(
    <QueryClientProvider client={client}>
      <CardNameItem suggestion={SUGGESTION} onDismiss={onDismiss} />
    </QueryClientProvider>,
  );
  return { onDismiss, invalidate };
}

describe("CardNameItem", () => {
  it("saves the name in place and refreshes the bell and finance", async () => {
    api.updateAccount.mockResolvedValue({});
    const { invalidate } = renderItem();

    expect(screen.getByLabelText("Card name")).toHaveValue("");
    fireEvent.change(screen.getByLabelText("Card name"), {
      target: { value: "  Millennia " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(api.updateAccount).toHaveBeenCalledWith("a6148", {
        name: "Millennia",
      }),
    );
    await waitFor(() => expect(invalidate).toHaveBeenCalled());
  });

  it("will not save an empty name", () => {
    renderItem();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("says so when the save fails", async () => {
    api.updateAccount.mockRejectedValue(new Error("boom"));
    renderItem();
    fireEvent.change(screen.getByLabelText("Card name"), {
      target: { value: "Millennia" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(
      await screen.findByText("That didn't save. Try again."),
    ).toBeVisible();
  });

  it("dismisses through the existing dismiss", () => {
    const { onDismiss } = renderItem();
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(onDismiss).toHaveBeenCalledWith("cn-1");
    expect(api.updateAccount).not.toHaveBeenCalled();
  });
});
