import { render, screen, fireEvent } from "@testing-library/react";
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
});
