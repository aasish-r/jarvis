import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { getViewComponent } from "../../viewComponents/registry";
import { ViewComponentHost } from "../../viewComponents/ViewComponentHost";
import { queryKeys } from "../../lib/queryKeys";
import type { Suggestion } from "../../types/api";
import "../../viewComponents";

const hooks = vi.hoisted(() => ({
  suggestions: [] as Suggestion[],
  loading: false,
}));

const actions = vi.hoisted(() => ({
  approve: vi.fn<(id: string) => Promise<{ approved: boolean }>>(async () => ({
    approved: true,
  })),
  dismiss: vi.fn<(id: string) => Promise<{ dismissed: boolean }>>(async () => ({
    dismissed: true,
  })),
  edit: vi.fn<(id: string, bodyText: string) => Promise<unknown>>(
    async () => ({}),
  ),
}));

vi.mock("../../hooks/useSuggestions", () => ({
  useSuggestions: () => ({
    suggestions: hooks.suggestions,
    loading: hooks.loading,
    count: hooks.suggestions.length,
  }),
  useConfirmHealthSuggestion: () => vi.fn(async () => ({})),
}));

vi.mock("../../hooks/useSuggestionReviewActions", () => ({
  useSuggestionReviewActions: () => actions,
}));

const api = vi.hoisted(() => ({
  updateSuggestionFields: vi.fn(),
}));

vi.mock("../../api/suggestions", () => ({
  updateSuggestionFields: api.updateSuggestionFields,
}));

function taskSuggestion(
  overrides: Partial<Suggestion> = {},
  parsedData: Record<string, unknown> = {},
): Suggestion {
  return {
    id: "s1",
    type: "task",
    body_text: "Spend 1 hour on up-skilling",
    parsed_data: {
      title: "Spend 1 hour on up-skilling",
      priority: 3,
      estimated_minutes: 60,
      effort_level: "light",
      effort_category: "deep_work",
      due_date: null,
      scheduled_date: "2026-11-02",
      scheduled_time: "09:00",
      ai_reasoning: "Builds the new skill while it is fresh.",
      ...parsedData,
    },
    goal_id: null,
    goal_name: null,
    input_source_id: "journal-1",
    created_at: "2026-10-29T09:00:00Z",
    ...overrides,
  };
}

function suggestionOfType(
  type: string,
  parsedData: Record<string, unknown> = {},
  overrides: Partial<Suggestion> = {},
): Suggestion {
  return {
    ...taskSuggestion(overrides),
    id: `${type}-1`,
    type,
    parsed_data: parsedData,
  };
}

function makeClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
}

function renderView(suggestion: Suggestion, client = makeClient()) {
  render(reviewElement(suggestion, client));
  return client;
}

/** The same tree `renderView` renders, for tests that swap the payload. */
function reviewElement(suggestion: Suggestion, client: QueryClient) {
  return (
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ViewComponentHost
          componentId="suggestions.review"
          payload={{ suggestion }}
        />
      </MemoryRouter>
    </QueryClientProvider>
  );
}

function showSuggestion(suggestion: Suggestion) {
  hooks.suggestions = [suggestion];
}

beforeEach(() => {
  hooks.suggestions = [];
  hooks.loading = false;
  actions.approve.mockReset();
  actions.dismiss.mockReset();
  actions.edit.mockReset();
  // Resolving a suggestion removes it from the pending list (the server's
  // `suggestions` effect); the Pane's resolved state reads that absence too.
  actions.approve.mockImplementation(async (id: string) => {
    hooks.suggestions = hooks.suggestions.filter(
      (suggestion) => suggestion.id !== id,
    );
    return { approved: true };
  });
  actions.dismiss.mockImplementation(async (id: string) => {
    hooks.suggestions = hooks.suggestions.filter(
      (suggestion) => suggestion.id !== id,
    );
    return { dismissed: true };
  });
  actions.edit.mockResolvedValue({});
  api.updateSuggestionFields.mockReset();
  api.updateSuggestionFields.mockResolvedValue(taskSuggestion());
});

describe("suggestions.review View Component", () => {
  it("registers as a Pane with no trust-spine actions", () => {
    const def = getViewComponent("suggestions.review");

    expect(def?.title).toBe("Review suggestion");
    expect(def?.form).toBe("pane");
    expect(def?.actions).toBeUndefined();
  });

  it("renders the task-shaped editable form from the snapshot", () => {
    const suggestion = taskSuggestion();
    showSuggestion(suggestion);

    renderView(suggestion);

    expect(screen.getByTestId("suggestion-review-view")).toHaveTextContent(
      "task",
    );
    expect(screen.getByTestId("suggestion-review-view")).toHaveTextContent(
      "from journal",
    );
    expect(screen.getByLabelText("Title")).toHaveValue(
      "Spend 1 hour on up-skilling",
    );
    expect(screen.getByLabelText("Priority")).toHaveValue("3");
    expect(screen.getByLabelText("Estimate (min)")).toHaveValue(60);
    expect(screen.getByLabelText("Effort level")).toHaveValue("light");
    expect(screen.getByLabelText("Effort category")).toHaveValue("deep_work");
    expect(screen.getByLabelText("Scheduled date")).toHaveValue("2026-11-02");
    expect(screen.getByLabelText("Scheduled time")).toHaveValue("09:00");
    expect(screen.getByRole("button", { name: "Repeat" })).toHaveTextContent(
      "Add repeat",
    );
    expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
    expect(
      screen.getByRole("button", { name: /approve/i }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Dismiss" })).toBeInTheDocument();
    // The extractor's reasoning is read-only provenance, never an input.
    expect(
      screen.getByText("Builds the new skill while it is fresh."),
    ).toBeInTheDocument();
  });

  it("offers exactly the canonical effort categories", () => {
    const suggestion = taskSuggestion();
    showSuggestion(suggestion);

    renderView(suggestion);

    const select = screen.getByLabelText<HTMLSelectElement>("Effort category");
    expect([...select.options].map((option) => option.value)).toEqual([
      "",
      "deep_work",
      "errand",
      "admin",
      "creative",
      "social",
      "exercise",
    ]);
  });

  it("saves only the task fields the user changed", async () => {
    const suggestion = taskSuggestion();
    showSuggestion(suggestion);
    api.updateSuggestionFields.mockResolvedValue(
      taskSuggestion({
        parsed_data: { ...suggestion.parsed_data, priority: 2 },
      }),
    );

    renderView(suggestion);
    fireEvent.change(screen.getByLabelText("Title"), {
      target: { value: "Spend 2 hours on up-skilling" },
    });
    fireEvent.change(screen.getByLabelText("Priority"), {
      target: { value: "2" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() =>
      expect(api.updateSuggestionFields).toHaveBeenCalledWith("s1", {
        title: "Spend 2 hours on up-skilling",
        priority: 2,
      }),
    );
  });

  it("adds a repeat and sends the wire rule with the save", async () => {
    const suggestion = taskSuggestion();
    showSuggestion(suggestion);

    renderView(suggestion);
    fireEvent.click(screen.getByRole("button", { name: "Repeat" }));
    fireEvent.click(screen.getByRole("button", { name: "Daily" }));
    fireEvent.click(screen.getByRole("button", { name: "Save repeat" }));

    expect(screen.getByRole("button", { name: "Repeat" })).toHaveTextContent(
      "Every day",
    );

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() =>
      expect(api.updateSuggestionFields).toHaveBeenCalledWith("s1", {
        repeat: { freq: "daily", interval: 1 },
      }),
    );
  });

  it("clears a repeat by sending an explicit null", async () => {
    const suggestion = taskSuggestion(
      {},
      {
        repeat: {
          freq: "weekly",
          interval: 1,
          weekdays: [0],
          month_day: null,
          until: null,
          count: null,
        },
        repeat_label: "Every Monday",
      },
    );
    showSuggestion(suggestion);

    renderView(suggestion);
    expect(screen.getByRole("button", { name: "Repeat" })).toHaveTextContent(
      "Every Monday",
    );

    fireEvent.click(screen.getByRole("button", { name: "Repeat" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove repeat" }));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() =>
      expect(api.updateSuggestionFields).toHaveBeenCalledWith("s1", {
        repeat: null,
      }),
    );
  });

  it("approves the suggestion and shows the resolved state", async () => {
    const suggestion = taskSuggestion();
    showSuggestion(suggestion);

    renderView(suggestion);
    fireEvent.click(screen.getByRole("button", { name: /approve/i }));

    await waitFor(() => expect(actions.approve).toHaveBeenCalledWith("s1"));
    expect(await screen.findByText("Approved.")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /approve/i }),
    ).not.toBeInTheDocument();
  });

  it("dismisses the suggestion and shows the resolved state", async () => {
    const suggestion = taskSuggestion();
    showSuggestion(suggestion);

    renderView(suggestion);
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));

    await waitFor(() => expect(actions.dismiss).toHaveBeenCalledWith("s1"));
    expect(await screen.findByText("Dismissed.")).toBeInTheDocument();
  });

  it("renders the health card for a health suggestion and dismisses from it", async () => {
    const suggestion = suggestionOfType("physical_health_issue", {
      issue_name: "Knee pain",
      source_excerpt: "My knee hurts after running.",
    });
    showSuggestion(suggestion);

    renderView(suggestion);

    const card = screen.getByLabelText(
      "Review health suggestion: Spend 1 hour on up-skilling",
    );
    expect(card).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Dismiss" }));

    await waitFor(() =>
      expect(actions.dismiss).toHaveBeenCalledWith("physical_health_issue-1"),
    );
    expect(await screen.findByText("Dismissed.")).toBeInTheDocument();
  });

  it("keeps a coaching offer's own labels and refreshes the conversation after approve", async () => {
    const suggestion = suggestionOfType("coaching_offer", {
      signal_kind: "busy_week",
      expires_at: "2099-01-01",
    });
    showSuggestion(suggestion);
    const client = makeClient();
    const invalidate = vi.spyOn(client, "invalidateQueries");

    renderView(suggestion, client);
    expect(screen.getByText("Spend 1 hour on up-skilling")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Talk it through" }));

    await waitFor(() =>
      expect(actions.approve).toHaveBeenCalledWith("coaching_offer-1"),
    );
    expect(invalidate).toHaveBeenCalledWith({
      queryKey: queryKeys.conversation(),
    });
    expect(await screen.findByText("Approved.")).toBeInTheDocument();
  });

  it("edits a generic suggestion's summary through the reparse mutation", async () => {
    const suggestion = suggestionOfType("learning", {
      lesson: "Write the spec before coding.",
      trigger_pattern: "Starting a feature.",
    });
    showSuggestion(suggestion);

    renderView(suggestion);
    expect(screen.getByText(/spec before coding/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("What Jarvis understood"), {
      target: { value: "Write a short spec before coding." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() =>
      expect(actions.edit).toHaveBeenCalledWith(
        "learning-1",
        "Write a short spec before coding.",
      ),
    );
  });

  it("shows the referenced learning's name instead of its id", () => {
    const suggestion = suggestionOfType(
      "learning_evidence",
      {
        learning_id: "44eb2439-44f9-4789-b874-15aed8c9a54f",
        polarity: "followed",
        summary: "Prioritised instead of staying scattered.",
        quote: "Did good focus today on work.",
      },
      { learning_title: "Prioritise through overwhelm" },
    );
    showSuggestion(suggestion);

    renderView(suggestion);

    expect(
      screen.getByText("Prioritise through overwhelm"),
    ).toBeInTheDocument();
    expect(screen.queryByText(/44eb2439/)).not.toBeInTheDocument();
  });

  it("says the suggestion is no longer pending when it left the bell", () => {
    hooks.suggestions = [];
    hooks.loading = false;

    renderView(taskSuggestion());

    expect(
      screen.getByText("This suggestion is no longer pending."),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /approve/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Dismiss" }),
    ).not.toBeInTheDocument();
  });

  it("shows an inline error when the direct save fails", async () => {
    api.updateSuggestionFields.mockRejectedValueOnce(
      new Error("Weekly repeats need at least one weekday."),
    );
    const suggestion = taskSuggestion();
    showSuggestion(suggestion);

    renderView(suggestion);
    fireEvent.change(screen.getByLabelText("Title"), {
      target: { value: "Spend 2 hours on up-skilling" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Weekly repeats need at least one weekday.",
    );
  });

  it("reports a rejected approve/dismiss inline and never calls the native alert", async () => {
    const suggestion = taskSuggestion();
    showSuggestion(suggestion);
    actions.approve.mockRejectedValueOnce(
      new Error("Suggestion is already approved."),
    );
    actions.dismiss.mockRejectedValueOnce(
      new Error("Suggestion was resolved elsewhere."),
    );
    const nativeAlert = vi.fn();
    vi.stubGlobal("alert", nativeAlert);

    try {
      renderView(suggestion);
      fireEvent.click(screen.getByRole("button", { name: /approve/i }));
      expect(await screen.findByRole("alert")).toHaveTextContent(
        "Suggestion is already approved.",
      );

      fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
      await waitFor(() =>
        expect(screen.getByRole("alert")).toHaveTextContent(
          "Suggestion was resolved elsewhere.",
        ),
      );
      expect(nativeAlert).not.toHaveBeenCalled();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("renders a chat-written repeat rule that omits the defaults", () => {
    // The Assistant can write {"freq": "daily"} with no interval; deriving the
    // label from that raw JSON used to produce "Every NaN days".
    const suggestion = taskSuggestion({}, { repeat: { freq: "daily" } });
    showSuggestion(suggestion);

    renderView(suggestion);

    const repeatControl = screen.getByRole("button", { name: "Repeat" });
    expect(repeatControl).toHaveTextContent("Every day");
    expect(repeatControl).not.toHaveTextContent("NaN");
  });

  it("does not leak a resolved outcome into the next suggestion", async () => {
    const first = taskSuggestion();
    const second = taskSuggestion({
      id: "s2",
      body_text: "Buy groceries",
      parsed_data: {
        title: "Buy groceries",
        priority: 3,
        estimated_minutes: null,
        effort_level: null,
        effort_category: null,
        due_date: null,
        scheduled_date: null,
        scheduled_time: null,
      },
    });
    showSuggestion(first);
    const client = makeClient();

    const { rerender } = render(reviewElement(first, client));
    fireEvent.click(screen.getByRole("button", { name: /approve/i }));
    await waitFor(() => expect(actions.approve).toHaveBeenCalledWith("s1"));
    expect(await screen.findByText("Approved.")).toBeInTheDocument();

    // The Panel Set reuses this component instance when the next review opens.
    hooks.suggestions = [second];
    rerender(reviewElement(second, client));

    expect(screen.queryByText("Approved.")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Title")).toHaveValue("Buy groceries");
    expect(
      screen.getByRole("button", { name: /approve/i }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Dismiss" })).toBeInTheDocument();
  });

  it("brings the review back when a dismissed suggestion is re-pended", async () => {
    const suggestion = taskSuggestion();
    showSuggestion(suggestion);
    const client = makeClient();

    const { rerender } = render(reviewElement(suggestion, client));
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(actions.dismiss).toHaveBeenCalledWith("s1"));
    expect(await screen.findByText("Dismissed.")).toBeInTheDocument();

    // Undo of a dismiss re-pends the same id; the resolved state must not
    // outlive the re-pend.
    hooks.suggestions = [suggestion];
    rerender(reviewElement(suggestion, client));

    expect(screen.queryByText("Dismissed.")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Title")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Dismiss" })).toBeInTheDocument();
  });
});
