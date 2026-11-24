import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { StatementUnlockItem } from "../../components/StatementUnlockItem";
import type { Suggestion } from "../../types/api";
import { ToastProvider } from "../../ui";

const api = vi.hoisted(() => ({
  saveUnlockFact: vi.fn(),
  submitUnlockPassword: vi.fn(),
  restoreMemory: vi.fn().mockResolvedValue({}),
}));

vi.mock("../../api/statementUnlock", () => ({
  saveUnlockFact: api.saveUnlockFact,
  submitUnlockPassword: api.submitUnlockPassword,
}));
vi.mock("../../api/memories", () => ({ restoreMemory: api.restoreMemory }));

afterEach(() => {
  api.saveUnlockFact.mockReset();
  api.submitUnlockPassword.mockReset();
  api.restoreMemory.mockClear();
});

function item(parsed: Record<string, unknown>): Suggestion {
  return {
    id: "su-1",
    type: "statement_unlock",
    body_text: "x",
    parsed_data: parsed,
    goal_id: null,
    goal_name: null,
    input_source_id: null,
    created_at: "2026-05-11T13:00:00Z",
  };
}

const FACT = {
  need: "fact",
  key: "date_of_birth:",
  field: "date_of_birth",
  scope: null,
  label: "Your date of birth",
  statements: [
    { kind: "card", statement_id: "s1", account_id: "a1", name: "SBI Card" },
    { kind: "card", statement_id: "s2", account_id: "a1", name: "SBI Card" },
  ],
  still_locked: false,
  resolved_by: null,
};

const PASSWORD = {
  need: "password",
  key: "a1",
  account_id: "a1",
  cas_scope: null,
  kind: "card",
  account_name: "SBI Card",
  issuer: "SBI",
  status: "wrong_password",
  tried: [
    {
      format_id: "sbi",
      label: "first 4 letters of your name + day and month of birth",
      source_url: "https://example.com/sbi",
      fields_used: ["first_name", "date_of_birth"],
    },
  ],
  statements: [],
  resolved_by: null,
};

function renderItem(parsed: Record<string, unknown>) {
  const client = new QueryClient();
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <StatementUnlockItem suggestion={item(parsed)} />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe("need: fact", () => {
  it("names the fact and the statement, with one masked input (AC6)", () => {
    renderItem(FACT);
    expect(
      screen.getByText(/Your date of birth: SBI Card opens with it/),
    ).toBeVisible();
    const input = screen.getByLabelText("Your date of birth");
    expect(input).toHaveAttribute("type", "password");
    expect(input).toHaveAttribute("autocomplete", "off");
    expect(screen.queryAllByRole("textbox")).toHaveLength(0);
  });

  it("saves, clears the input and shows the statement being read (AC7)", async () => {
    api.saveUnlockFact.mockResolvedValue({ opened: 2, still_waiting: 0 });
    renderItem(FACT);
    const input = screen.getByLabelText("Your date of birth");
    fireEvent.change(input, { target: { value: "01-02-1990" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText(/Reading the statement/);
    expect(api.saveUnlockFact).toHaveBeenCalledWith({
      field: "date_of_birth",
      scope: null,
      value: "01-02-1990",
    });
  });

  it("shows how to type a date, and says so when it can't read one", async () => {
    api.saveUnlockFact.mockRejectedValue({
      response: {
        status: 400,
        data: { detail: "date_of_birth is not valid." },
      },
    });
    renderItem(FACT);
    const input = screen.getByLabelText("Your date of birth");
    expect(input).toHaveAttribute("placeholder", "As DD/MM/YYYY");
    fireEvent.change(input, { target: { value: "07/04/90" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText(
      "Jarvis couldn't read that. Type it as DD/MM/YYYY.",
    );
    expect(screen.queryByText(/07\/04\/90/)).toBeNull();
  });

  it("says it still did not open, and clears the input (AC7)", async () => {
    api.saveUnlockFact.mockResolvedValue({ opened: 0, still_waiting: 2 });
    renderItem(FACT);
    const input = screen.getByLabelText("Your date of birth");
    fireEvent.change(input, { target: { value: "01-02-1990" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText(/still didn't open/);
    expect(input).toHaveValue("");
  });
});

describe("need: password", () => {
  it("explains the format, source and facts used, values hidden (AC13)", () => {
    renderItem(PASSWORD);
    expect(
      screen.getByText(/first 4 letters of your name \+ day and month/),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "Source" })).toHaveAttribute(
      "href",
      "https://example.com/sbi",
    );
    expect(
      screen.getByText(/Facts used: your first name, your date of birth/),
    ).toBeVisible();
    expect(screen.getByLabelText("Statement password")).toHaveAttribute(
      "type",
      "password",
    );
  });

  it("replaces one of the facts inline (AC13)", async () => {
    api.saveUnlockFact.mockResolvedValue({ opened: 1, still_waiting: 0 });
    renderItem(PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Your date of birth" }));
    fireEvent.change(screen.getByLabelText("New your date of birth"), {
      target: { value: "02-02-1990" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save fact" }));
    await screen.findByText(/Reading the statement/);
    expect(api.saveUnlockFact).toHaveBeenCalledWith({
      field: "date_of_birth",
      scope: null,
      value: "02-02-1990",
    });
  });

  it("saves a replaced customer ID under the institution, not the issuer key", async () => {
    api.saveUnlockFact.mockResolvedValue({ opened: 1, still_waiting: 0 });
    renderItem({
      ...PASSWORD,
      issuer: "hdfc",
      institution: "HDFC Bank",
      tried: [
        {
          format_id: "hdfc-cust",
          label: "your customer ID",
          source_url: null,
          fields_used: ["customer_id"],
        },
      ],
    });
    fireEvent.click(screen.getByRole("button", { name: /customer ID/i }));
    const input = screen.getByLabelText(/^New /);
    fireEvent.change(input, { target: { value: "C-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Save fact" }));
    await screen.findByText(/Reading the statement/);
    expect(api.saveUnlockFact).toHaveBeenCalledWith({
      field: "customer_id",
      scope: "HDFC Bank",
      value: "C-1",
    });
  });

  it("sends the typed password, clears it, and toasts a corrected fact with Undo (AC15)", async () => {
    api.submitUnlockPassword.mockResolvedValue({
      opened: 1,
      learned_format: null,
      corrected_fact: {
        memory_id: "m1",
        field: "date_of_birth",
        label: "your date of birth",
      },
    });
    renderItem(PASSWORD);
    const input = screen.getByLabelText("Statement password");
    fireEvent.change(input, { target: { value: "ABCD0302" } });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    await screen.findByText("Updated your date of birth");
    expect(api.submitUnlockPassword).toHaveBeenCalledWith({
      account_id: "a1",
      password: "ABCD0302", // pragma: allowlist secret
    });
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(api.restoreMemory).toHaveBeenCalledWith("m1"));
  });

  it("shows no value after a failed submit and clears the input", async () => {
    api.submitUnlockPassword.mockRejectedValue(new Error("422"));
    renderItem(PASSWORD);
    const input = screen.getByLabelText("Statement password");
    fireEvent.change(input, { target: { value: "ABCD0302" } });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    await screen.findByText(/didn't save/);
    expect(input).toHaveValue("");
    expect(document.body.textContent).not.toContain("ABCD0302");
  });
});
