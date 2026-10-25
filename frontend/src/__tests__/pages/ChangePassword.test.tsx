import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ChangePassword } from "../../pages/ChangePassword";

function renderPage(
  onChangePassword: (
    currentPassword: string,
    newPassword: string,
  ) => Promise<void> = vi.fn(async () => {}),
  onSignOut: () => void = vi.fn(),
) {
  render(
    <MemoryRouter initialEntries={["/change-password"]}>
      <Routes>
        <Route
          path="/change-password"
          element={
            <ChangePassword
              onChangePassword={onChangePassword}
              onSignOut={onSignOut}
            />
          }
        />
        <Route path="/" element={<h1>Home page</h1>} />
      </Routes>
    </MemoryRouter>,
  );
  return onChangePassword;
}

function fillFields({
  current,
  next,
  confirm,
}: {
  current?: string;
  next?: string;
  confirm?: string;
}) {
  if (current !== undefined) {
    fireEvent.change(screen.getByLabelText(/current or temporary password/i), {
      target: { value: current },
    });
  }
  if (next !== undefined) {
    fireEvent.change(screen.getByLabelText(/^new password$/i), {
      target: { value: next },
    });
  }
  if (confirm !== undefined) {
    fireEvent.change(screen.getByLabelText(/confirm password/i), {
      target: { value: confirm },
    });
  }
}

function submit() {
  fireEvent.click(screen.getByRole("button", { name: /change password/i }));
}

describe("ChangePassword page", () => {
  it("explains why the user must choose a new password", () => {
    renderPage();

    expect(
      screen.getByText(
        /You signed in with a temporary password\. Choose a new password to continue\./i,
      ),
    ).toBeInTheDocument();
  });

  it("submits the current and new password and navigates home", async () => {
    const onChangePassword = renderPage();

    fillFields({
      current: "temp-password",
      next: "new-password",
      confirm: "new-password",
    });
    submit();

    await waitFor(() =>
      expect(onChangePassword).toHaveBeenCalledWith(
        "temp-password",
        "new-password",
      ),
    );
    expect(
      await screen.findByRole("heading", { name: "Home page" }),
    ).toBeInTheDocument();
  });

  it("rejects a new password shorter than 8 characters", () => {
    const onChangePassword = renderPage();

    fillFields({ current: "temp-password", next: "short", confirm: "short" });
    submit();

    expect(screen.getByRole("alert")).toHaveTextContent(/at least 8/i);
    expect(onChangePassword).not.toHaveBeenCalled();
  });

  it("rejects mismatched new and confirm passwords", () => {
    const onChangePassword = renderPage();

    fillFields({
      current: "temp-password",
      next: "new-password",
      confirm: "different-password",
    });
    submit();

    expect(screen.getByRole("alert")).toHaveTextContent(/do not match/i);
    expect(onChangePassword).not.toHaveBeenCalled();
  });

  it("asks for the current password when it is missing", () => {
    const onChangePassword = renderPage();

    fillFields({ next: "new-password", confirm: "new-password" });
    submit();

    expect(screen.getByRole("alert")).toHaveTextContent(/current/i);
    expect(onChangePassword).not.toHaveBeenCalled();
  });

  it("shows the server error and stays on the page", async () => {
    const onChangePassword = renderPage(
      vi.fn(async () => {
        throw new Error("Current password is incorrect");
      }),
    );

    fillFields({
      current: "wrong-password",
      next: "new-password",
      confirm: "new-password",
    });
    submit();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /current password is incorrect/i,
    );
    expect(onChangePassword).toHaveBeenCalledWith(
      "wrong-password",
      "new-password",
    );
    expect(screen.queryByText("Home page")).not.toBeInTheDocument();
  });

  it("offers a sign-out escape hatch for an expired temporary password", () => {
    const onSignOut = vi.fn();
    renderPage(undefined, onSignOut);

    fireEvent.click(
      screen.getByRole("button", { name: /use a different account/i }),
    );

    expect(onSignOut).toHaveBeenCalledTimes(1);
  });
});
