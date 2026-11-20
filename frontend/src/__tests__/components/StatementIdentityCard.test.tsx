import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { StatementIdentityCard } from "../../components/finance/StatementIdentityCard";
import type { FinanceStatementState } from "../../types/finance";

const EMPTY: FinanceStatementState = {
  identity: {
    first_name_set: false,
    last_name_set: false,
    date_of_birth_set: false,
    pan_set: false,
    card_last4s_set: false,
    mobile_set: false,
  },
  questions: [],
};

afterEach(cleanup);

function type(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

describe("StatementIdentityCard", () => {
  it("saves what was typed, then forgets it", async () => {
    const onSaveIdentity = vi.fn().mockResolvedValue(undefined);
    render(
      <StatementIdentityCard
        state={EMPTY}
        onSaveIdentity={onSaveIdentity}
        onSavePassword={vi.fn()}
      />,
    );
    const save = screen.getByRole("button", {
      name: "Save statement identity",
    });
    expect(save).toBeDisabled();

    type("First name", "Asha");
    type("PAN", "ABCDE1234F");
    type("Card last 4 digits (optional)", "1234, 5678");
    fireEvent.click(save);

    await waitFor(() =>
      expect(onSaveIdentity).toHaveBeenCalledWith({
        first_name: "Asha",
        pan: "ABCDE1234F",
        card_last4s: ["1234", "5678"],
      }),
    );
    await waitFor(() => expect(screen.getByLabelText("PAN")).toHaveValue(""));
  });

  it("only says a saved field is saved, and can remove it", async () => {
    const onSaveIdentity = vi.fn().mockResolvedValue(undefined);
    render(
      <StatementIdentityCard
        state={{
          ...EMPTY,
          identity: { ...EMPTY.identity, pan_set: true },
        }}
        onSaveIdentity={onSaveIdentity}
        onSavePassword={vi.fn()}
      />,
    );
    expect(screen.getByLabelText("PAN")).toHaveValue("");
    expect(screen.getByLabelText("PAN")).toHaveAttribute(
      "placeholder",
      "Saved",
    );
    fireEvent.click(screen.getByRole("button", { name: "Remove PAN" }));
    expect(onSaveIdentity).toHaveBeenCalledWith({ pan: null });
  });

  it("takes the optional registered mobile, write-only like PAN", async () => {
    const onSaveIdentity = vi.fn().mockResolvedValue(undefined);
    const { rerender } = render(
      <StatementIdentityCard
        state={EMPTY}
        onSaveIdentity={onSaveIdentity}
        onSavePassword={vi.fn()}
      />,
    );
    type("Registered mobile", "9876543210");
    fireEvent.click(
      screen.getByRole("button", { name: "Save statement identity" }),
    );
    await waitFor(() =>
      expect(onSaveIdentity).toHaveBeenCalledWith({ mobile: "9876543210" }),
    );
    rerender(
      <StatementIdentityCard
        state={{ ...EMPTY, identity: { ...EMPTY.identity, mobile_set: true } }}
        onSaveIdentity={onSaveIdentity}
        onSavePassword={vi.fn()}
      />,
    );
    expect(screen.getByLabelText("Registered mobile")).toHaveValue("");
    expect(screen.getByLabelText("Registered mobile")).toHaveAttribute(
      "placeholder",
      "Saved",
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Remove Registered mobile" }),
    );
    expect(onSaveIdentity).toHaveBeenLastCalledWith({ mobile: null });
  });

  it("asks for a locked card's password, one question per card", async () => {
    const onSavePassword = vi.fn().mockResolvedValue(undefined);
    render(
      <StatementIdentityCard
        state={{
          ...EMPTY,
          questions: [
            {
              account_id: "a1",
              account_name: "HDFC Bank Credit Card",
              issuer: "hdfc",
              status: "needs_password",
              statement_date: "2026-11-16",
            },
          ],
        }}
        onSaveIdentity={vi.fn()}
        onSavePassword={onSavePassword}
      />,
    );
    expect(
      screen.getByText(/HDFC Bank Credit Card statement is locked/),
    ).toBeInTheDocument();
    type("HDFC Bank Credit Card statement password", "hunter2");
    fireEvent.click(
      screen.getByRole("button", {
        name: "Save HDFC Bank Credit Card statement password",
      }),
    );
    await waitFor(() =>
      expect(onSavePassword).toHaveBeenCalledWith("a1", "hunter2"),
    );
  });

  it("says a saved card password did not open the statement", () => {
    render(
      <StatementIdentityCard
        state={{
          ...EMPTY,
          questions: [
            {
              account_id: "a1",
              account_name: "ICICI Bank Credit Card",
              issuer: "icici",
              status: "wrong_password",
              statement_date: null,
            },
          ],
        }}
        onSaveIdentity={vi.fn()}
        onSavePassword={vi.fn()}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(/didn't open/);
  });
});
