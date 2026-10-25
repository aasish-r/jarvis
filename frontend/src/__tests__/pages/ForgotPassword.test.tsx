import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ForgotPassword } from "../../pages/ForgotPassword";

const GENERIC_SUCCESS =
  "If that email is registered, we've sent a temporary password.";

function renderPage(
  onRequestReset: (email: string) => Promise<string> = vi.fn(
    async () => GENERIC_SUCCESS,
  ),
) {
  render(
    <MemoryRouter>
      <ForgotPassword onRequestReset={onRequestReset} />
    </MemoryRouter>,
  );
  return onRequestReset;
}

describe("ForgotPassword page", () => {
  it("requests a reset for the submitted email", async () => {
    const onRequestReset = renderPage();

    fireEvent.change(screen.getByLabelText(/email/i), {
      target: { value: "ada@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    expect(onRequestReset).toHaveBeenCalledWith("ada@example.com");
    expect(await screen.findByText(GENERIC_SUCCESS)).toBeInTheDocument();
  });

  it("shows the generic confirmation and hides the form after submitting", async () => {
    renderPage();

    fireEvent.change(screen.getByLabelText(/email/i), {
      target: { value: "someone-unknown@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    expect(await screen.findByText(GENERIC_SUCCESS)).toBeInTheDocument();
    expect(screen.queryByLabelText(/email/i)).not.toBeInTheDocument();
  });

  it("validates that an email was entered before submitting", async () => {
    const onRequestReset = renderPage();

    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    expect(screen.getByRole("alert")).toHaveTextContent(/enter your email/i);
    expect(onRequestReset).not.toHaveBeenCalled();
  });

  it("shows an error and keeps the form when the request fails", async () => {
    const onRequestReset = renderPage(
      vi.fn(async () => {
        throw new Error("network down");
      }),
    );

    fireEvent.change(screen.getByLabelText(/email/i), {
      target: { value: "ada@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/try again/i);
    expect(screen.getByLabelText(/email/i)).toBeInTheDocument();
    expect(onRequestReset).toHaveBeenCalledTimes(1);
    expect(screen.queryByText(GENERIC_SUCCESS)).not.toBeInTheDocument();
  });

  it("links back to the sign-in page", () => {
    renderPage();

    expect(
      screen.getByRole("link", { name: /back to sign in/i }),
    ).toHaveAttribute("href", "/login");
  });
});
