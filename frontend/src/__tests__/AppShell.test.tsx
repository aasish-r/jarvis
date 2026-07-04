import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "../components/AppShell";

vi.mock("../hooks/useSettings", () => ({
  useSettings: () => ({
    settings: { rail_collapsed_by_page: {} },
    update: vi.fn(),
  }),
}));

vi.mock("../stores/tasksPageStore", () => ({
  useTasksPageStore: () => ({ onDragEnd: undefined }),
}));

vi.mock("../stores/plannerPageStore", () => ({
  usePlannerPageStore: () => ({ onDragEnd: undefined }),
}));

vi.mock("../components/BellDropdown", () => ({
  BellDropdown: () => <div data-testid="bell" />,
}));

vi.mock("../components/TopNav", () => ({
  TopNav: () => <header data-testid="topnav" />,
}));

vi.mock("../components/CompanionRail", () => ({
  CompanionRail: () => <aside data-testid="rail" />,
}));

describe("AppShell", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("hides the companion rail on the learnings page", () => {
    render(
      <MemoryRouter initialEntries={["/learnings"]}>
        <Routes>
          <Route
            path="/"
            element={<AppShell userName="Test User" onLogout={vi.fn()} />}
          >
            <Route path="learnings" element={<div>Learnings page</div>} />
          </Route>
        </Routes>
      </MemoryRouter>,
    );

    expect(screen.getByText("Learnings page")).toBeInTheDocument();
    expect(screen.queryByTestId("rail")).not.toBeInTheDocument();
  });

  it("hides the companion rail on nested planner routes", () => {
    render(
      <MemoryRouter initialEntries={["/planner/sessions/block-1"]}>
        <Routes>
          <Route
            path="/"
            element={<AppShell userName="Test User" onLogout={vi.fn()} />}
          >
            <Route
              path="planner/sessions/:blockId"
              element={<div>Resolution page</div>}
            />
          </Route>
        </Routes>
      </MemoryRouter>,
    );

    expect(screen.getByText("Resolution page")).toBeInTheDocument();
    expect(screen.queryByTestId("rail")).not.toBeInTheDocument();
  });
});
