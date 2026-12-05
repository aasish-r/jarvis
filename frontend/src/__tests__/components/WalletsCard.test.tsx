import { useState } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { WalletLines } from "../../components/finance/WalletsCard";
import type { FinanceWallet, FinanceWallets } from "../../types/finance";

function wallet(over: Partial<FinanceWallet> = {}): FinanceWallet {
  return {
    account_id: "w1",
    name: "Amazon Pay",
    institution: null,
    last4: null,
    balance_minor: null,
    balance_as_of: null,
    spent_this_month_minor: 48_831,
    discovered: false,
    ...over,
  };
}

function data(...wallets: FinanceWallet[]): FinanceWallets {
  return {
    wallets,
    total_balance_minor: null,
    spent_this_month_minor: 0,
  };
}

describe("WalletLines", () => {
  it("renders nothing without wallets", () => {
    const onSet = vi.fn();
    const { container, rerender } = render(
      <WalletLines wallets={data()} onSetBalance={onSet} />,
    );
    expect(container).toBeEmptyDOMElement();
    rerender(<WalletLines wallets={null} onSetBalance={onSet} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("lists wallets with balance or Set balance, no spend, and the footnote", () => {
    render(
      <WalletLines
        wallets={data(
          wallet(),
          wallet({
            account_id: "w2",
            name: "FASTag",
            last4: "4821",
            balance_minor: 120_000,
            spent_this_month_minor: 0,
          }),
        )}
        onSetBalance={vi.fn()}
      />,
    );
    const card = screen.getByTestId("money-wallets");
    expect(card).toHaveTextContent("Amazon Pay");
    expect(card).not.toHaveTextContent("spent this month");
    expect(screen.queryByTestId("wallet-spent")).not.toBeInTheDocument();
    expect(card).toHaveTextContent("FASTag ••4821");
    expect(screen.getByTestId("wallet-balance")).toHaveTextContent("₹1,200");
    expect(screen.getAllByRole("button", { name: /Set balance/ })).toHaveLength(
      1,
    );
    expect(card).toHaveTextContent("Not part of Available");
  });

  it("saves a stated balance through onSetBalance and shows it", async () => {
    const onSet = vi.fn().mockResolvedValue(undefined);
    function Harness() {
      const [w, setW] = useState(data(wallet()));
      return (
        <WalletLines
          wallets={w}
          onSetBalance={async (id, minor) => {
            await onSet(id, minor);
            setW(data(wallet({ balance_minor: minor })));
          }}
        />
      );
    }
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: /Set balance/ }));
    fireEvent.change(screen.getByLabelText("Balance"), {
      target: { value: "2,500.50" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSet).toHaveBeenCalledWith("w1", 250_050));
    await waitFor(() =>
      expect(screen.getByTestId("wallet-balance")).toHaveTextContent(
        "₹2,500.50",
      ),
    );
    expect(
      screen.queryByRole("button", { name: /Set balance/ }),
    ).not.toBeInTheDocument();
  });

  it("rejects an invalid balance without saving", async () => {
    const onSet = vi.fn();
    render(<WalletLines wallets={data(wallet())} onSetBalance={onSet} />);
    fireEvent.click(screen.getByRole("button", { name: /Set balance/ }));
    fireEvent.change(screen.getByLabelText("Balance"), {
      target: { value: "abc" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Enter a valid balance",
    );
    expect(onSet).not.toHaveBeenCalled();
  });
});
