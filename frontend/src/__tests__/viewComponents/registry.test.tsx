import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  canRenderInForm,
  getViewComponent,
  getViewComponentForm,
  registeredViewComponentIds,
  VIEW_COMPONENT_FORMS,
  viewsByForm,
} from "../../viewComponents/registry";
import { ViewComponentHost } from "../../viewComponents/ViewComponentHost";
import type { ViewPayload } from "../../viewComponents/registry";
import "../../viewComponents";

const PAYLOADS: Record<string, ViewPayload> = {
  "tasks.list": {
    tasks: [
      { id: "1", title: "Ship ticket 24", status: "confirmed" },
      { id: "2", title: "Review the diff", status: "scheduled" },
    ],
  },
  "tasks.board": {
    board: {
      pending_review: [],
      confirmed: [{ id: "1", title: "Ship ticket 24", status: "confirmed" }],
      scheduled: [],
      in_progress: [],
      done: [],
      skipped: [],
    },
  },
  "tasks.backlog": {
    tasks: [{ id: "1", title: "Ship ticket 24", status: "confirmed" }],
  },
  "tasks.today": {
    date: "2026-09-15",
    tasks: [{ id: "1", title: "Ship ticket 24", status: "scheduled" }],
  },
};

describe("View Component registry", () => {
  it("maps a component id to a registered component", () => {
    expect(getViewComponent("tasks.list")).toBeDefined();
    expect(getViewComponent("tasks.board")).toBeDefined();
    expect(getViewComponent("tasks.backlog")).toBeDefined();
    expect(getViewComponent("tasks.today")).toBeDefined();
    expect(getViewComponent("assistant.confirmation")).toBeDefined();
    expect(getViewComponent("does.not.exist")).toBeUndefined();
  });

  it("renders each registered component from a typed payload", () => {
    const ids = registeredViewComponentIds();
    expect(ids.length).toBeGreaterThan(0);

    for (const id of ids) {
      const payload = PAYLOADS[id];
      if (!payload) continue;
      const { unmount } = render(
        <ViewComponentHost componentId={id} payload={payload} />,
      );
      expect(screen.getByText("Ship ticket 24")).toBeInTheDocument();
      unmount();
    }
  });

  it("falls back to text when the component id is not registered", () => {
    render(<ViewComponentHost componentId="unknown.view" payload={{}} />);
    expect(screen.getByText(/isn't available/i)).toBeInTheDocument();
  });

  it("declares a valid form for every registered component", () => {
    const ids = registeredViewComponentIds();
    expect(ids.length).toBeGreaterThan(0);

    for (const id of ids) {
      expect(VIEW_COMPONENT_FORMS).toContain(getViewComponentForm(id));
    }
  });

  it("resolves components by form", () => {
    expect(getViewComponentForm("assistant.confirmation")).toBe("pane");
    expect(getViewComponentForm("tasks.board")).toBe("both");
    expect(getViewComponentForm("does.not.exist")).toBeUndefined();

    const workspaceIds = viewsByForm("workspace").map((def) => def.id);
    expect(workspaceIds).toContain("tasks.board");
    expect(workspaceIds).not.toContain("assistant.confirmation");

    const paneIds = viewsByForm("pane").map((def) => def.id);
    expect(paneIds).toContain("assistant.confirmation");
    expect(paneIds).toContain("tasks.list");

    expect(canRenderInForm("assistant.confirmation", "workspace")).toBe(false);
    expect(canRenderInForm("tasks.list", "workspace")).toBe(true);
    expect(canRenderInForm("does.not.exist", "pane")).toBe(false);
  });
});
