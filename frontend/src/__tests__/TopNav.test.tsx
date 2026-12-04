import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TopNav } from "../components/TopNav";

describe("TopNav", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("keeps Journal in the Reflect menu and has no Learnings or Guidelines destination", () => {
    render(
      <MemoryRouter>
        <TopNav
          userName="Test User"
          onLogout={vi.fn()}
          bellSlot={<div />}
          railCollapsed={false}
          onToggleRail={vi.fn()}
        />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole("button", { name: /menu/i }));

    expect(screen.getByRole("link", { name: "Journal" })).toHaveAttribute(
      "href",
      "/journal",
    );
    expect(
      screen.queryByRole("link", { name: "Learnings" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Guidelines" }),
    ).not.toBeInTheDocument();
  });

  it("does not expose Weekly summary in Reflect", () => {
    render(
      <MemoryRouter>
        <TopNav userName="Test" onLogout={vi.fn()} bellSlot={<div />} />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole("button", { name: /menu/i }));

    expect(screen.queryByText("Weekly summary")).not.toBeInTheDocument();
  });

  it("shows one Health entry, and Focus under Reflect, not on the bar", () => {
    render(
      <MemoryRouter>
        <TopNav userName="Test User" onLogout={vi.fn()} bellSlot={<div />} />
      </MemoryRouter>,
    );

    const nav = screen.getByRole("navigation");
    const labels = Array.from(nav.querySelectorAll("a")).map((a) =>
      a.textContent?.replace(/\s*▾$/, "").trim(),
    );
    expect(labels).toEqual(["Reflect", "Health", "Planner", "Money"]);
    expect(screen.getByRole("link", { name: "Health" })).toHaveAttribute(
      "href",
      "/health",
    );
    fireEvent.mouseEnter(screen.getByRole("link", { name: /reflect/i }));
    expect(screen.getByRole("menuitem", { name: "Journal" })).toHaveAttribute(
      "href",
      "/journal",
    );
    expect(screen.getByRole("menuitem", { name: "Focus" })).toHaveAttribute(
      "href",
      "/focus",
    );
    for (const gone of ["Physical", "Mental", "Wholistic Health View"]) {
      expect(screen.queryByText(gone)).not.toBeInTheDocument();
    }

    fireEvent.mouseEnter(screen.getByRole("link", { name: /planner/i }));
    expect(screen.getByRole("menuitem", { name: "Calendar" })).toHaveAttribute(
      "href",
      "/planner",
    );
    expect(screen.getByRole("menuitem", { name: "Goals" })).toHaveAttribute(
      "href",
      "/goals",
    );
    expect(
      screen.queryByRole("menuitem", { name: "Progress" }),
    ).not.toBeInTheDocument();
  });
});
