import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToastProvider, useToast } from "../ui";

function Harness() {
  const toast = useToast();
  return (
    <div>
      <button onClick={() => toast({ message: "Saved" })}>show</button>
      <button onClick={() => toast({ message: "Failed", tone: "danger" })}>
        fail
      </button>
    </div>
  );
}

describe("useToast", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("throws when used outside the provider", () => {
    expect(() => render(<Harness />)).toThrow(
      "useToast must be used within <ToastProvider>",
    );
  });

  it("shows a single notice and replaces it instead of stacking", () => {
    render(
      <ToastProvider>
        <Harness />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByText("show"));
    expect(screen.getAllByRole("status")).toHaveLength(1);
    fireEvent.click(screen.getByText("fail"));
    const notices = screen.getAllByRole("alert");
    expect(notices).toHaveLength(1);
    expect(notices[0]).toHaveTextContent("Failed");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("auto-dismisses after the duration", () => {
    vi.useFakeTimers();
    render(
      <ToastProvider>
        <Harness />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByText("show"));
    expect(screen.getByRole("status")).toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(4000);
    });
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });
});
