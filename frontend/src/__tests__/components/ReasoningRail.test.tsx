import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { ReasoningRail } from "../../components/ReasoningRail";

describe("ReasoningRail", () => {
  it("shows a final work-target shortfall with the proposal", () => {
    render(
      <MemoryRouter>
        <ReasoningRail
          guidelines={[]}
          softWarnings={[
            {
              guideline_id: "work-hours",
              detail:
                "180 minutes of work planned; 60 minutes short of the 4-hour target.",
            },
          ]}
          proposal={{
            blocks: [],
            skipped_tasks: [],
            plan_summary: "A compact plan.",
          }}
        />
      </MemoryRouter>,
    );

    expect(
      screen.getByText(
        "180 minutes of work planned; 60 minutes short of the 4-hour target.",
      ),
    ).toBeInTheDocument();
  });
});
