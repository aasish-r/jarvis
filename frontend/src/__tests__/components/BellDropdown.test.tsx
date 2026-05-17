import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { BellCard } from "../../components/BellCard";
import type { Suggestion } from "../../types/api";

function make(over: Partial<Suggestion>): Suggestion {
  return {
    id: "s1",
    type: "meal",
    body_text: "paneer bhurji",
    parsed_data: {
      meal_name: "paneer bhurji",
      total_kcal: 480,
      ingredients: [{ name: "paneer", qty: 200, unit: "g", kcal: 216 }],
    },
    goal_id: null,
    goal_name: null,
    input_source_id: "src-1",
    created_at: "2026-05-11T13:00:00Z",
    ...over,
  };
}

function wrap(children: React.ReactNode) {
  return <MemoryRouter>{children}</MemoryRouter>;
}

describe("BellCard new suggestion types", () => {
  it("renders meal totals and a Review on /fitness link", () => {
    render(
      wrap(
        <BellCard
          suggestion={make({})}
          expanded={true}
          onToggleExpand={vi.fn()}
          onApprove={vi.fn()}
          onDismiss={vi.fn()}
          onEdit={vi.fn()}
        />,
      ),
    );
    expect(screen.getByText(/480 kcal/)).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /review on \/fitness/i });
    expect(link.getAttribute("href")).toContain("/fitness?suggestion=s1");
  });

  it("renders weight summary", () => {
    render(
      wrap(
        <BellCard
          suggestion={make({
            type: "weight",
            parsed_data: { weight_kg: 72.4, date: "2026-05-11" },
          })}
          expanded={true}
          onToggleExpand={vi.fn()}
          onApprove={vi.fn()}
          onDismiss={vi.fn()}
          onEdit={vi.fn()}
        />,
      ),
    );
    expect(screen.getByText(/72.4 kg/)).toBeInTheDocument();
  });

  it("renders workout summary", () => {
    render(
      wrap(
        <BellCard
          suggestion={make({
            type: "workout",
            parsed_data: { exercise_name: "run", duration_minutes: 30 },
          })}
          expanded={true}
          onToggleExpand={vi.fn()}
          onApprove={vi.fn()}
          onDismiss={vi.fn()}
          onEdit={vi.fn()}
        />,
      ),
    );
    expect(screen.getByText(/run/)).toBeInTheDocument();
    expect(screen.getByText(/30/)).toBeInTheDocument();
  });

  it("renders fitness_milestone summary", () => {
    render(
      wrap(
        <BellCard
          suggestion={make({
            type: "fitness_milestone",
            parsed_data: { title: "First pull-up", category: "strength" },
          })}
          expanded={true}
          onToggleExpand={vi.fn()}
          onApprove={vi.fn()}
          onDismiss={vi.fn()}
          onEdit={vi.fn()}
        />,
      ),
    );
    expect(screen.getByText(/First pull-up/)).toBeInTheDocument();
  });
});
