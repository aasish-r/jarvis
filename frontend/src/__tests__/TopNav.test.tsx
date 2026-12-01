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

  it("groups existing destinations under Health and Planner", () => {
    render(
      <MemoryRouter>
        <TopNav userName="Test User" onLogout={vi.fn()} bellSlot={<div />} />
      </MemoryRouter>,
    );

    fireEvent.mouseEnter(screen.getByRole("link", { name: /health/i }));

    expect(screen.getByRole("link", { name: "Physical" })).toHaveAttribute(
      "href",
      "/fitness",
    );
    expect(screen.getByRole("link", { name: "Mental" })).toHaveAttribute(
      "href",
      "/mental-health",
    );
    expect(
      screen.queryByRole("link", { name: "Sleep" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Wholistic Health View" }),
    ).toHaveAttribute("href", "/health");

    fireEvent.mouseEnter(screen.getByRole("link", { name: /planner/i }));
    expect(screen.getByRole("link", { name: "Calendar" })).toHaveAttribute(
      "href",
      "/planner",
    );
    expect(screen.getByRole("link", { name: "Goals" })).toHaveAttribute(
      "href",
      "/goals",
    );
    expect(screen.getByRole("link", { name: "Progress" })).toHaveAttribute(
      "href",
      "/progress",
    );
  });
});
