import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { WorkspaceDnd } from "../../components/WorkspaceDnd";

describe("WorkspaceDnd", () => {
  it("renders its children inside a workspace-scoped drag surface", () => {
    render(
      <WorkspaceDnd onDragEnd={vi.fn()}>
        <div>draggable content</div>
      </WorkspaceDnd>,
    );

    expect(screen.getByText("draggable content")).toBeInTheDocument();
  });

  it("accepts a custom overlay renderer for the Planner Workspace", () => {
    const renderOverlay = vi.fn();
    render(
      <WorkspaceDnd onDragEnd={vi.fn()} renderOverlay={renderOverlay}>
        <div>slot content</div>
      </WorkspaceDnd>,
    );

    // No drag is active, so the overlay renderer is not called until drag start.
    expect(renderOverlay).not.toHaveBeenCalled();
    expect(screen.getByText("slot content")).toBeInTheDocument();
  });
});
