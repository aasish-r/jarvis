import { render, screen } from "@testing-library/react";
import { Outlet } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";

const auth = vi.hoisted(() => ({
  user: { id: "user-1", name: "Test User" } as {
    id: string;
    name: string;
  } | null,
  mustChangePassword: false,
  error: null as string | null,
  retry: vi.fn(),
}));

vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({
    user: auth.user,
    loading: false,
    error: auth.error,
    retry: auth.retry,
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
    mustChangePassword: auth.mustChangePassword,
    requestPasswordReset: vi.fn(),
    changePassword: vi.fn(),
  }),
}));

vi.mock("../components/AppShell", () => ({
  AppShell: () => <Outlet />,
}));

vi.mock("../pages/HealthVisitBrief", () => ({
  HealthVisitBrief: () => <h1>Visit brief page</h1>,
}));

describe("App", () => {
  beforeEach(() => {
    auth.user = { id: "user-1", name: "Test User" };
    auth.mustChangePassword = false;
    auth.error = null;
    auth.retry.mockReset();
  });

  it("routes authenticated visit briefs to their page", async () => {
    window.history.pushState({}, "", "/health/visit-brief?domain=physical");

    render(<App />);

    // Route pages are loaded on demand, so the page resolves after a tick.
    expect(
      await screen.findByRole("heading", { name: "Visit brief page" }),
    ).toBeInTheDocument();
  });

  it("offers a retry instead of redirecting when the session check is unreachable", () => {
    auth.error = "Jarvis isn't reachable right now.";
    window.history.pushState({}, "", "/tasks");

    render(<App />);

    expect(
      screen.getByRole("heading", {
        name: "Jarvis isn't reachable right now.",
      }),
    ).toBeInTheDocument();
    // The URL (and token) must survive a transient outage.
    expect(window.location.pathname).toBe("/tasks");
  });

  it("does not expose the removed Sleep workspace route", () => {
    window.history.pushState({}, "", "/sleep");

    render(<App />);

    expect(
      screen.queryByRole("heading", { name: /sleep/i }),
    ).not.toBeInTheDocument();
  });

  it("no longer routes /planner/sessions/:blockId to a resolution page", () => {
    window.history.pushState({}, "", "/planner/sessions/block-1");

    render(<App />);

    expect(screen.queryByText("Loading session...")).not.toBeInTheDocument();
    expect(screen.queryByText("Post-session check-in")).not.toBeInTheDocument();
  });

  it("renders forgot-password for logged-out visitors", () => {
    auth.user = null;
    window.history.pushState({}, "", "/forgot-password");

    render(<App />);

    expect(
      screen.getByRole("heading", { name: "Forgot password" }),
    ).toBeInTheDocument();
  });

  it("sends a forced-change user to the change-password page", () => {
    auth.mustChangePassword = true;
    window.history.pushState({}, "", "/");

    render(<App />);

    expect(
      screen.getByRole("heading", { name: "Choose a new password" }),
    ).toBeInTheDocument();
  });
});
