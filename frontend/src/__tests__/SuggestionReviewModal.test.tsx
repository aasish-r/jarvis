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

describe("SuggestionReviewModal coaching items (#179)", () => {
  function coaching(type: string, bodyText: string): Suggestion {
    return {
      ...suggestion,
      id: `${type}-1`,
      type,
      body_text: bodyText,
      parsed_data: { expires_at: "2099-01-01" },
    };
  }

  it("turns a candidate approval into a promise, without a prose editor", () => {
    render(
      <MemoryRouter>
        <SuggestionReviewModal
          suggestion={coaching(
            "coaching_candidate",
            "You wrote: “I should run more” — did you mean that as a promise?",
          )}
          onClose={vi.fn()}
          onApprove={vi.fn().mockResolvedValue(undefined)}
          onDismiss={vi.fn().mockResolvedValue(undefined)}
          onEdit={vi.fn().mockResolvedValue(undefined)}
        />
      </MemoryRouter>,
    );

    expect(
      screen.getByText("Did you mean this as a promise?"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Make it a promise" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Not now" })).toBeInTheDocument();
    expect(
      screen.queryByLabelText(/what jarvis understood/i),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Save changes" }),
    ).not.toBeInTheDocument();
  });

  it("offers to talk an offer through", () => {
    render(
      <MemoryRouter>
        <SuggestionReviewModal
          suggestion={coaching(
            "coaching_offer",
            "Your week reads busy — run in the mornings so you don't miss them?",
          )}
          onClose={vi.fn()}
          onApprove={vi.fn().mockResolvedValue(undefined)}
          onDismiss={vi.fn().mockResolvedValue(undefined)}
          onEdit={vi.fn().mockResolvedValue(undefined)}
        />
      </MemoryRouter>,
    );

    expect(screen.getByText("Talk this through?")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Talk it through" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Not now" })).toBeInTheDocument();
  });
});
