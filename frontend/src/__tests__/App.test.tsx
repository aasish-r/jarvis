import { render, screen } from "@testing-library/react";
import { Outlet } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import App from "../App";

vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({
    user: { id: "user-1", name: "Test User" },
    loading: false,
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
  }),
}));

vi.mock("../components/AppShell", () => ({
  AppShell: () => <Outlet />,
}));

vi.mock("../pages/HealthVisitBrief", () => ({
  HealthVisitBrief: () => <h1>Visit brief page</h1>,
}));

vi.mock("../pages/Sleep", () => ({
  Sleep: () => <h1>Sleep workspace page</h1>,
}));

describe("App", () => {
  it("routes authenticated visit briefs to their page", () => {
    window.history.pushState({}, "", "/health/visit-brief?domain=physical");

    render(<App />);

    expect(
      screen.getByRole("heading", { name: "Visit brief page" }),
    ).toBeInTheDocument();
  });

  it("routes the Sleep workspace deep link to its page", () => {
    window.history.pushState({}, "", "/sleep");

    render(<App />);

    expect(
      screen.getByRole("heading", { name: "Sleep workspace page" }),
    ).toBeInTheDocument();
  });

  it("no longer routes /planner/sessions/:blockId to a resolution page", () => {
    window.history.pushState({}, "", "/planner/sessions/block-1");

    render(<App />);

    expect(screen.queryByText("Loading session...")).not.toBeInTheDocument();
    expect(screen.queryByText("Post-session check-in")).not.toBeInTheDocument();
  });
});
