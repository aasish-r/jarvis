import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TopNav } from "../components/TopNav";

describe("TopNav", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows the learnings destination in the mobile reflect menu", () => {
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

    expect(screen.getByRole("link", { name: "Learnings" })).toHaveAttribute(
      "href",
      "/learnings",
    );
  });

  it("labels the physical health destination in the track menu", () => {
    render(
      <MemoryRouter>
        <TopNav
          userName="Test User"
          onLogout={vi.fn()}
          bellSlot={<div />}
        />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Track" }));

    expect(
      screen.getByRole("link", { name: "Physical Health" }),
    ).toHaveAttribute("href", "/fitness");
  });
});
