import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AccountsCard } from "../../components/finance/AccountsCard";
import type { FinanceAccount } from "../../types/finance";

function account(over: Partial<FinanceAccount> = {}): FinanceAccount {
  return {
    id: "w1",
    name: "Amazon Pay",
    kind: "wallet",
    institution: "Amazon Pay",
    last4: null,
    balance_minor: 0,
    currency: "INR",
    is_archived: false,
    discovered: false,
    balance_as_of: null,
    created_at: "2026-11-23T05:31:00Z",
    updated_at: "2026-11-23T05:31:00Z",
    ...over,
  };
}

describe("AccountsCard wallets (#544)", () => {
  it("renaming a wallet with no stated balance never sets it to ₹0", async () => {
    const onUpdate = vi.fn().mockResolvedValue(undefined);
    render(
      <AccountsCard
        accounts={[account()]}
        onCreate={vi.fn()}
        onUpdate={onUpdate}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Edit Amazon Pay" }));
    const name = screen.getByLabelText("Name");
    fireEvent.change(name, { target: { value: "Amazon Pay balance" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(onUpdate).toHaveBeenCalledTimes(1));
    const [, body] = onUpdate.mock.calls[0];
    expect(body.name).toBe("Amazon Pay balance");
    expect(body).not.toHaveProperty("balance_minor");
  });

  it("editing a wallet with a stated balance keeps sending it", async () => {
    const onUpdate = vi.fn().mockResolvedValue(undefined);
    render(
      <AccountsCard
        accounts={[
          account({
            balance_minor: 124_000,
            balance_as_of: "2026-11-23T06:00:00Z",
          }),
        ]}
        onCreate={vi.fn()}
        onUpdate={onUpdate}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Edit Amazon Pay" }));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(onUpdate).toHaveBeenCalledTimes(1));
    expect(onUpdate.mock.calls[0][1].balance_minor).toBe(124_000);
  });

  it("lists a wallet with no stated balance as not set, never ₹0", () => {
    render(
      <AccountsCard
        accounts={[
          account(),
          account({
            id: "w2",
            name: "FASTag",
            balance_minor: 31_000,
            balance_as_of: "2026-11-20T06:00:00Z",
          }),
        ]}
        onCreate={vi.fn()}
        onUpdate={vi.fn()}
      />,
    );
    expect(screen.getByText("Balance not set")).toBeInTheDocument();
    expect(screen.queryByText("₹0")).not.toBeInTheDocument();
    expect(screen.getByText("₹310")).toBeInTheDocument();
  });
});
