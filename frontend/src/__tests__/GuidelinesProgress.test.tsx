import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { GuidelinesProgress } from "../components/GuidelinesProgress";

function renderProgress(
  guidelines: Parameters<typeof GuidelinesProgress>[0]["guidelines"],
) {
  return render(
    <MemoryRouter>
      <GuidelinesProgress guidelines={guidelines} />
    </MemoryRouter>,
  );
}

describe("GuidelinesProgress", () => {
  it("keeps an add guideline link visible when guidelines already exist", () => {
    renderProgress([
      {
        guideline_id: "g-1",
        kind: "generic",
        dow_applies_today: true,
        is_hard: false,
        generic: { text: "Sleep by midnight" },
        rule_violations: [],
      },
    ]);

    expect(
      screen.getByRole("link", { name: /add another guideline/i }),
    ).toHaveAttribute("href", "/guidelines");
  });

  it("still exposes the guidelines page when none apply today", () => {
    renderProgress([
      {
        guideline_id: "g-1",
        kind: "generic",
        dow_applies_today: false,
        is_hard: false,
        generic: { text: "No social media before lunch" },
        rule_violations: [],
      },
    ]);

    expect(
      screen.getByText(/none apply today/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /add another guideline/i }),
    ).toHaveAttribute("href", "/guidelines");
  });
});
