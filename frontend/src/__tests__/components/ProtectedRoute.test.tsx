import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ProtectedRoute } from "../../components/ProtectedRoute";

function renderAt(path: string, element: ReactNode) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/" element={element} />
        <Route path="/login" element={<p>Login page</p>} />
        <Route path="/change-password" element={<p>Change password page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("ProtectedRoute", () => {
  it("renders children for a signed-in user", () => {
    renderAt(
      "/",
      <ProtectedRoute user={{ id: "user-1" }} loading={false}>
        <p>Secret page</p>
      </ProtectedRoute>,
    );

    expect(screen.getByText("Secret page")).toBeInTheDocument();
  });

  it("shows the loading state while the session check runs", () => {
    renderAt(
      "/",
      <ProtectedRoute user={null} loading>
        <p>Secret page</p>
      </ProtectedRoute>,
    );

    expect(screen.getByRole("status")).toHaveTextContent("Loading");
    expect(screen.queryByText("Login page")).not.toBeInTheDocument();
  });

  it("redirects a signed-out visitor to login", () => {
    renderAt(
      "/",
      <ProtectedRoute user={null} loading={false}>
        <p>Secret page</p>
      </ProtectedRoute>,
    );

    expect(screen.getByText("Login page")).toBeInTheDocument();
  });

  it("offers a retry instead of redirecting when the backend is unreachable", () => {
    const onRetry = vi.fn();
    renderAt(
      "/",
      <ProtectedRoute
        user={null}
        loading={false}
        error="Jarvis isn't reachable right now."
        onRetry={onRetry}
      >
        <p>Secret page</p>
      </ProtectedRoute>,
    );

    expect(
      screen.getByRole("heading", {
        name: "Jarvis isn't reachable right now.",
      }),
    ).toBeInTheDocument();
    // A transient outage must not bounce a logged-in user to /login.
    expect(screen.queryByText("Login page")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("sends a forced-change user to the change-password page", () => {
    renderAt(
      "/",
      <ProtectedRoute
        user={{ id: "user-1", must_change_password: true }}
        loading={false}
        mustChangePassword
      >
        <p>Secret page</p>
      </ProtectedRoute>,
    );

    expect(screen.getByText("Change password page")).toBeInTheDocument();
  });
});
