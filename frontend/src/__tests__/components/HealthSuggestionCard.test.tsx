import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Suggestion } from "../../types/api";

const confirmMock = vi.fn();
const findExactMock = vi.fn();
vi.mock("../../api/health", () => ({
  confirmHealthSuggestion: (...args: unknown[]) => confirmMock(...args),
  findExactHealthIssue: (...args: unknown[]) => findExactMock(...args),
}));

import { HealthSuggestionCard } from "../../components/HealthSuggestionCard";

const suggestion: Suggestion = {
  id: "health-s1",
  type: "physical_health_issue",
  body_text: "I also wrote a note about my weekend.",
  parsed_data: {
    domain: "physical",
    issue_name: "Swollen legs",
    category: "Other",
    start_date: "2026-07-20",
    duration_text: "two days",
    severity: 6,
    user_context: "after trekking",
    source_excerpt: "My legs were swollen after trekking.",
  },
  goal_id: null,
  goal_name: null,
  input_source_id: "journal-1",
  created_at: "2026-07-25T10:00:00Z",
};

function wrapper({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: {
            queries: { retry: false },
            mutations: { retry: false },
          },
        })
      }
    >
      {children}
    </QueryClientProvider>
  );
}

describe("HealthSuggestionCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    confirmMock.mockResolvedValue({});
    findExactMock.mockResolvedValue([]);
  });

  it("shows the journal evidence and only extracted health details", () => {
    render(
      <HealthSuggestionCard suggestion={suggestion} onDismiss={vi.fn()} />,
      { wrapper },
    );

    expect(
      screen.getByText("My legs were swollen after trekking."),
    ).toBeVisible();
    expect(screen.queryByText(suggestion.body_text)).not.toBeInTheDocument();
    expect(screen.getByText("Swollen legs")).toBeVisible();
    expect(screen.getByText("Other")).toBeVisible();
    expect(screen.getByText("2026-07-20")).toBeVisible();
    expect(screen.getByText("two days")).toBeVisible();
    expect(screen.getByText("6/10")).toBeVisible();
    expect(screen.getByText("after trekking")).toBeVisible();
    expect(screen.queryByText("Body area")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Confirm" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Edit details" })).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Merge with existing issue" }),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Dismiss" })).toBeVisible();
  });

  it("labels absent facts without inventing them", () => {
    render(
      <HealthSuggestionCard
        suggestion={{
          ...suggestion,
          parsed_data: {
            domain: "physical",
            issue_name: "Swollen legs",
            category: "Other",
          },
        }}
        onDismiss={vi.fn()}
      />,
      { wrapper },
    );

    expect(screen.getByText("Severity not stated")).toBeVisible();
    expect(screen.getByText("Date not stated")).toBeVisible();
    expect(screen.getByText("Duration not stated")).toBeVisible();
    expect(screen.getByText("Context not stated")).toBeVisible();
  });

  it("reports whether the editable health fields are open", () => {
    render(
      <HealthSuggestionCard suggestion={suggestion} onDismiss={vi.fn()} />,
      { wrapper },
    );

    const edit = screen.getByRole("button", { name: "Edit details" });
    expect(edit).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(edit);
    expect(edit).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByLabelText("Issue name")).toBeVisible();
  });

  it("derives the domain from the suggestion type and preserves missing category", async () => {
    render(
      <HealthSuggestionCard
        suggestion={{
          ...suggestion,
          type: "mental_health_issue",
          parsed_data: { issue_name: "Anxiety" },
        }}
        onDismiss={vi.fn()}
      />,
      { wrapper },
    );

    expect(screen.getByText("Category not stated")).toBeVisible();
    expect(screen.queryByText("Other")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));

    await waitFor(() => expect(confirmMock).toHaveBeenCalled());
    const payload = confirmMock.mock.calls[0][1];
    expect(payload).toMatchObject({ domain: "mental", category: undefined });
    expect(payload).not.toHaveProperty("source_excerpt");
  });

  it("confirms the edited structured payload and keeps edits after a failed request", async () => {
    confirmMock.mockRejectedValueOnce(new Error("offline"));
    render(
      <HealthSuggestionCard suggestion={suggestion} onDismiss={vi.fn()} />,
      { wrapper },
    );

    fireEvent.click(screen.getByRole("button", { name: "Edit details" }));
    fireEvent.change(screen.getByLabelText("Severity"), {
      target: { value: "8" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));

    await waitFor(() =>
      expect(confirmMock).toHaveBeenCalledWith(
        "health-s1",
        expect.objectContaining({
          domain: "physical",
          issue_name: "Swollen legs",
          severity: 8,
          start_date: "2026-07-20",
        }),
      ),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Couldn’t confirm",
    );
    expect(screen.getByLabelText("Severity")).toHaveValue(8);
  });

  it("confirms against the selected existing issue", async () => {
    findExactMock.mockResolvedValue([
      { id: "issue-2", display_name: "Swollen legs" },
    ]);
    render(
      <HealthSuggestionCard suggestion={suggestion} onDismiss={vi.fn()} />,
      { wrapper },
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Merge with existing issue" }),
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "Use existing: Swollen legs" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));

    await waitFor(() =>
      expect(confirmMock).toHaveBeenCalledWith(
        "health-s1",
        expect.objectContaining({ issue_id: "issue-2", issue_name: undefined }),
      ),
    );
  });

  it("closes its review after a successful confirmation", async () => {
    const onConfirmed = vi.fn();
    render(
      <HealthSuggestionCard
        suggestion={suggestion}
        onDismiss={vi.fn()}
        onConfirmed={onConfirmed}
      />,
      { wrapper },
    );

    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));

    await waitFor(() => expect(onConfirmed).toHaveBeenCalledOnce());
  });
});
