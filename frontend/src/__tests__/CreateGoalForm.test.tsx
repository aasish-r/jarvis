import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CreateGoalForm } from "../components/CreateGoalForm";

describe("CreateGoalForm", () => {
  it("submits name and why", () => {
    const onSubmit = vi.fn();
    render(<CreateGoalForm onSubmit={onSubmit} onCancel={vi.fn()} />);

    fireEvent.change(screen.getByPlaceholderText(/working toward/i), {
      target: { value: "Run a marathon" },
    });
    fireEvent.change(screen.getByPlaceholderText(/matter/i), {
      target: { value: "turning 35" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create goal/i }));

    expect(onSubmit).toHaveBeenCalledWith({
      name: "Run a marathon",
      why: "turning 35",
    });
  });

  it("submits with empty why when user leaves it blank", () => {
    const onSubmit = vi.fn();
    render(<CreateGoalForm onSubmit={onSubmit} onCancel={vi.fn()} />);
    fireEvent.change(screen.getByPlaceholderText(/working toward/i), {
      target: { value: "Learn piano" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create goal/i }));
    expect(onSubmit).toHaveBeenCalledWith({ name: "Learn piano", why: "" });
  });

  it("disables submit when name is empty even if why is filled", () => {
    const onSubmit = vi.fn();
    render(<CreateGoalForm onSubmit={onSubmit} onCancel={vi.fn()} />);
    fireEvent.change(screen.getByPlaceholderText(/matter/i), {
      target: { value: "only the why" },
    });
    const btn = screen.getByRole("button", { name: /create goal/i });
    expect(btn).toBeDisabled();
  });

  it("calls onCancel on Escape", () => {
    const onCancel = vi.fn();
    render(<CreateGoalForm onSubmit={vi.fn()} onCancel={onCancel} />);
    fireEvent.keyDown(screen.getByPlaceholderText(/working toward/i), {
      key: "Escape",
    });
    expect(onCancel).toHaveBeenCalled();
  });
});
