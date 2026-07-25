import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, fireEvent } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { BellCard } from "../components/BellCard";
import type { Suggestion } from "../types/api";

function makeSuggestion(overrides: Partial<Suggestion> = {}): Suggestion {
  return {
    id: "s1",
    type: "task",
    body_text: "Write the quarterly report",
    parsed_data: {
      priority: 4,
      estimated_minutes: 90,
      effort_level: "high",
      effort_category: "deep",
      due_date: "2026-05-15",
      scheduled_date: "2026-05-12",
      scheduled_time: "14:00",
      ai_reasoning: "Blocked by two other tasks; high leverage.",
    },
    goal_id: null,
    goal_name: null,
    input_source_id: null,
    created_at: "2026-05-09T12:00:00Z",
    ...overrides,
  };
}

function healthWrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{children}</QueryClientProvider>;
}

describe("BellCard", () => {
  it("calls onToggleExpand when metadata row is clicked", () => {
    const onToggleExpand = vi.fn();
    render(
      <BellCard
        suggestion={makeSuggestion()}
        expanded={false}
        onToggleExpand={onToggleExpand}
        onApprove={vi.fn()}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /show details/i }));
    expect(onToggleExpand).toHaveBeenCalledTimes(1);
  });

  it("does not call onToggleExpand when Approve is clicked", () => {
    const onToggleExpand = vi.fn();
    const onApprove = vi.fn();
    render(
      <BellCard
        suggestion={makeSuggestion()}
        expanded={false}
        onToggleExpand={onToggleExpand}
        onApprove={onApprove}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /approve/i }));
    expect(onApprove).toHaveBeenCalledTimes(1);
    expect(onToggleExpand).not.toHaveBeenCalled();
  });

  it("uses the health review card instead of the generic approval flow", () => {
    render(
      <BellCard
        suggestion={makeSuggestion({
          type: "physical_health_issue",
          body_text: "My legs were swollen after trekking.",
          parsed_data: { domain: "physical", issue_name: "Swollen legs", category: "Other" },
        })}
        expanded={false}
        onToggleExpand={vi.fn()}
        onApprove={vi.fn()}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    { wrapper: healthWrapper });

    expect(screen.getByRole("button", { name: "Confirm" })).toBeVisible();
    expect(screen.queryByRole("button", { name: /approve/i })).not.toBeInTheDocument();
  });

  it("does not call onApprove when Enter is pressed inside a descendant button", () => {
    const onApprove = vi.fn();
    render(
      <BellCard
        suggestion={makeSuggestion()}
        expanded={false}
        onToggleExpand={vi.fn()}
        onApprove={onApprove}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    );
    const toggle = screen.getByRole("button", { name: /show details/i });
    fireEvent.keyDown(toggle, { key: "Enter" });
    expect(onApprove).not.toHaveBeenCalled();
  });

  it("does not render details when collapsed", () => {
    render(
      <BellCard
        suggestion={makeSuggestion()}
        expanded={false}
        onToggleExpand={vi.fn()}
        onApprove={vi.fn()}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    );
    expect(screen.queryByText(/Priority/)).not.toBeInTheDocument();
  });

  it("renders task details grid when expanded", () => {
    render(
      <BellCard
        suggestion={makeSuggestion()}
        expanded={true}
        onToggleExpand={vi.fn()}
        onApprove={vi.fn()}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    );
    expect(screen.getByText("Priority")).toBeInTheDocument();
    expect(screen.getByText("P4")).toBeInTheDocument();
    expect(screen.getByText("~90m")).toBeInTheDocument();
    expect(screen.getByText("high · deep")).toBeInTheDocument();
    expect(screen.getByText("2026-05-15")).toBeInTheDocument();
    expect(screen.getByText("2026-05-12 14:00")).toBeInTheDocument();
    expect(screen.getByText(/Blocked by two other tasks/)).toBeInTheDocument();
  });

  it("renders em-dashes for missing task fields", () => {
    render(
      <BellCard
        suggestion={makeSuggestion({
          parsed_data: { priority: 2 },
        })}
        expanded={true}
        onToggleExpand={vi.fn()}
        onApprove={vi.fn()}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    );
    expect(screen.getByText("P2")).toBeInTheDocument();
    // Estimate, Effort, Due date, Scheduled should all be em-dash
    const dashes = screen.getAllByText("—");
    expect(dashes.length).toBeGreaterThanOrEqual(4);
  });

  it("renders generic key/value list for non-task types", () => {
    render(
      <BellCard
        suggestion={makeSuggestion({
          type: "fitness",
          parsed_data: {
            exercise_name: "deadlift",
            duration_minutes: 45,
            is_pr: true,
          },
        })}
        expanded={true}
        onToggleExpand={vi.fn()}
        onApprove={vi.fn()}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    );
    expect(screen.getByText(/Exercise name/)).toBeInTheDocument();
    expect(screen.getByText("deadlift")).toBeInTheDocument();
    expect(screen.getByText("45")).toBeInTheDocument();
    expect(screen.getByText("true")).toBeInTheDocument();
  });

  it("renders learning suggestion details", () => {
    render(
      <BellCard
        suggestion={{
          id: "s1",
          type: "learning",
          body_text: "Don't put a high bar to start",
          parsed_data: {
            lesson: "A 30 minute start is still useful momentum.",
            trigger_pattern: "Waiting for a perfect 1 hour session.",
            reframe: "Starting small beats skipping.",
          },
          goal_id: null,
          goal_name: null,
          input_source_id: "journal-1",
          created_at: new Date().toISOString(),
        }}
        expanded={true}
        onToggleExpand={vi.fn()}
        onApprove={vi.fn()}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    );
    expect(
      screen.getByText("A 30 minute start is still useful momentum."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Starting small beats skipping."),
    ).toBeInTheDocument();
  });

  it("renders learning evidence suggestion details", () => {
    render(
      <BellCard
        suggestion={{
          id: "s2",
          type: "learning_evidence",
          body_text: "Skipped because there was no full hour.",
          parsed_data: {
            learning_id: "learn-1",
            learning_title: "Don't put a high bar to start",
            polarity: "drifted",
            summary: "Skipped because there was no full hour.",
            quote: "no full hour",
          },
          goal_id: null,
          goal_name: null,
          input_source_id: "journal-1",
          created_at: new Date().toISOString(),
        }}
        expanded={true}
        onToggleExpand={vi.fn()}
        onApprove={vi.fn()}
        onDismiss={vi.fn()}
        onEdit={vi.fn()}
      />,
    );
    expect(screen.getByText("drifted")).toBeInTheDocument();
    expect(
      screen.getByText("Don't put a high bar to start"),
    ).toBeInTheDocument();
    expect(
      screen.getAllByText("Skipped because there was no full hour."),
    ).toHaveLength(2);
  });
});
