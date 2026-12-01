import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { BellCard, SuggestionDetails } from "../components/BellCard";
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
    },
    goal_id: null,
    goal_name: null,
    input_source_id: "journal-1",
    created_at: "2026-05-09T12:00:00Z",
    ...overrides,
  };
}

describe("BellCard", () => {
  it("opens the compact suggestion row", () => {
    const onOpen = vi.fn();
    render(<BellCard suggestion={makeSuggestion()} onOpen={onOpen} />);

    fireEvent.click(
      screen.getByRole("button", { name: /task: write the quarterly report/i }),
    );
    expect(onOpen).toHaveBeenCalledOnce();
    expect(screen.getByText(/from journal/)).toBeInTheDocument();
  });

  it("keeps task details available for the review pane", () => {
    render(<SuggestionDetails suggestion={makeSuggestion()} />);

    expect(screen.getByText("P4")).toBeInTheDocument();
    expect(screen.getByText("~90m")).toBeInTheDocument();
    expect(screen.getByText("high · deep")).toBeInTheDocument();
  });

  it("shows the server's repeat label on the task details", () => {
    render(
      <SuggestionDetails
        suggestion={makeSuggestion({
          parsed_data: {
            ...makeSuggestion().parsed_data,
            repeat_label: "Every Monday",
          },
        })}
      />,
    );

    expect(screen.getByText("Repeat")).toBeInTheDocument();
    expect(screen.getByText("Every Monday")).toBeInTheDocument();
  });

  it("derives the repeat label from the rule when the server omitted it", () => {
    render(
      <SuggestionDetails
        suggestion={makeSuggestion({
          parsed_data: {
            ...makeSuggestion().parsed_data,
            repeat: {
              freq: "weekly",
              interval: 1,
              weekdays: [0],
              month_day: null,
              until: null,
              count: null,
            },
          },
        })}
      />,
    );

    expect(screen.getByText("Mon")).toBeInTheDocument();
  });

  it("notes when a task looks like one that already exists", () => {
    render(
      <SuggestionDetails
        suggestion={makeSuggestion({
          parsed_data: {
            priority: 3,
            similar_task: {
              id: "task-1",
              reference_number: 1116,
              title: "Finalise maid",
              status: "scheduled",
            },
          },
        })}
      />,
    );

    expect(
      screen.getByText("Similar to existing task #1116 Finalise maid"),
    ).toBeInTheDocument();
  });

  it("shows a lesson's text and the owner's own words", () => {
    render(
      <SuggestionDetails
        suggestion={makeSuggestion({
          type: "lesson",
          parsed_data: {
            text: "Focus is better before lunch.",
            quote: "I focus so much better before lunch",
          },
        })}
      />,
    );

    expect(
      screen.getByText("Focus is better before lunch."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("I focus so much better before lunch"),
    ).toBeInTheDocument();
  });

  it("keeps the meal review link available in modal details", () => {
    render(
      <MemoryRouter>
        <SuggestionDetails
          suggestion={makeSuggestion({
            type: "meal",
            parsed_data: {
              meal_name: "Paneer bhurji",
              total_kcal: 480,
              ingredients: [],
            },
          })}
        />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole("link", { name: /review on \/fitness/i }),
    ).toHaveAttribute("href", "/fitness?suggestion=s1");
  });
});

describe("BellCard coaching items (#179)", () => {
  it("labels a check-back and its task provenance", () => {
    render(
      <BellCard
        suggestion={makeSuggestion({
          type: "coaching_check_back",
          body_text: "You said “Run twice this week”. How did it go?",
          input_source_id: null,
          parsed_data: { expires_at: "2099-01-01" },
        })}
        onOpen={vi.fn()}
      />,
    );

    expect(screen.getByText("Check-back")).toBeInTheDocument();
    expect(screen.getByText(/from your tasks/)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /^Check-back: You said/ }),
    ).toBeInTheDocument();
  });

  it("labels an offer", () => {
    render(
      <BellCard
        suggestion={makeSuggestion({
          type: "coaching_offer",
          body_text: "Run in the mornings?",
          input_source_id: null,
          parsed_data: { expires_at: "2099-01-01" },
        })}
        onOpen={vi.fn()}
      />,
    );

    expect(screen.getByText("Plan offer")).toBeInTheDocument();
  });
});
