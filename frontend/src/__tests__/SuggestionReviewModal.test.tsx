import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { SuggestionReviewModal } from "../components/SuggestionReviewModal";
import type { Suggestion } from "../types/api";

const suggestion: Suggestion = {
  id: "s1",
  type: "task",
  body_text: "Call amma",
  parsed_data: { priority: 3 },
  goal_id: null,
  goal_name: null,
  input_source_id: "journal-1",
  created_at: "2026-08-02T00:10:00Z",
};

describe("SuggestionReviewModal", () => {
  it("cycles Shift+Tab from the first control to the last control", async () => {
    render(
      <MemoryRouter>
        <SuggestionReviewModal
          suggestion={suggestion}
          onClose={vi.fn()}
          onApprove={vi.fn().mockResolvedValue(undefined)}
          onDismiss={vi.fn().mockResolvedValue(undefined)}
          onEdit={vi.fn().mockResolvedValue(undefined)}
        />
      </MemoryRouter>,
    );

    const close = screen.getByRole("button", { name: "Close" });
    await waitFor(() => expect(close).toHaveFocus());
    fireEvent.keyDown(close, { key: "Tab", shiftKey: true });

    expect(screen.getByRole("button", { name: "Dismiss" })).toHaveFocus();
  });
});
