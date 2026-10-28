import { DndContext } from "@dnd-kit/core";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  SuggestedPlanLayer,
  type SuggestedPlanLayerProps,
} from "../../components/SuggestedPlanLayer";
import { TimeGrid } from "../../components/TimeGrid";
import { suggestedPlanProgress } from "../../hooks/useSuggestedPlan";
import type { SuggestedPlan } from "../../types/planner";

vi.mock("../../hooks/useOpenTasks", () => ({
  useOpenTasks: () => ({ tasks: [], loading: false, error: null }),
}));

function mockReducedMotion(reducedMotion: boolean) {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: reducedMotion,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

const plan: SuggestedPlan = {
  date: "2026-05-28",
  blocks: [
    {
      starts_at: "09:00",
      ends_at: "09:30",
      block_type: "focus",
      life_area: "work",
      task_ids: ["task-work"],
    },
    {
      starts_at: "11:30",
      ends_at: "12:00",
      block_type: "focus",
      life_area: "personal",
      task_ids: ["task-personal"],
    },
    {
      starts_at: "14:45",
      ends_at: "15:00",
      block_type: "focus",
      life_area: "work",
      task_ids: ["task-work"],
    },
  ],
  skipped_tasks: [],
};

const taskMap = {
  "task-work": "Write the spec",
  "task-personal": "Call the dentist",
};

function renderLayer(props: Partial<SuggestedPlanLayerProps> = {}) {
  return render(
    <SuggestedPlanLayer
      plan={plan}
      blockStatuses={{ 0: "pending", 1: "pending", 2: "pending" }}
      acceptingBlockIndices={[]}
      onAccept={vi.fn()}
      onReject={vi.fn()}
      taskMap={taskMap}
      {...props}
    />,
  );
}

function blockBody(cell: HTMLElement): HTMLElement {
  const body = cell.querySelector<HTMLElement>(".overflow-hidden");
  expect(body).not.toBeNull();
  return body as HTMLElement;
}

describe("suggestedPlanProgress", () => {
  it("counts decided blocks and reports whether any are pending", () => {
    expect(suggestedPlanProgress(null, {})).toEqual({
      resolvedCount: 0,
      hasPendingBlocks: false,
    });
    expect(suggestedPlanProgress(plan, { 0: "accepted" })).toEqual({
      resolvedCount: 1,
      hasPendingBlocks: true,
    });
    expect(suggestedPlanProgress(plan, {})).toEqual({
      resolvedCount: 0,
      hasPendingBlocks: true,
    });
    expect(
      suggestedPlanProgress(plan, {
        0: "accepted",
        1: "rejected",
        2: "rejected",
      }),
    ).toEqual({ resolvedCount: 3, hasPendingBlocks: false });
  });
});

describe("SuggestedPlanLayer", () => {
  beforeEach(() => mockReducedMotion(true));

  it("renders only the blocks the page's view policy allows", () => {
    renderLayer({ isBlockVisible: (block) => block.life_area === "work" });

    const cells = screen.getAllByRole("gridcell");
    expect(cells).toHaveLength(2);
    expect(cells[0]).toHaveAccessibleName(/Write the spec, 09:00 – 09:30/);
    expect(cells[1]).toHaveAccessibleName(/Write the spec, 14:45 – 15:00/);
  });

  it("unmounts accepted and rejected blocks and keeps the pending one", () => {
    renderLayer({
      blockStatuses: { 0: "accepted", 1: "rejected", 2: "pending" },
    });

    const cells = screen.getAllByRole("gridcell");
    expect(cells).toHaveLength(1);
    expect(cells[0]).toHaveAccessibleName(/14:45 – 15:00/);
  });

  it("renders nothing without a suggestion", () => {
    const { container } = renderLayer({ plan: null });
    expect(container).toBeEmptyDOMElement();
  });

  it("places ghost blocks with the shared time-grid mapping and formatter", () => {
    renderLayer();

    const [first, , third] = screen.getAllByRole("gridcell");
    // 09:00 → 9 * 96px; 30 minutes → 48px.
    expect(first).toHaveStyle({ top: "864px", height: "48px" });
    // 14:45 → 14 * 96 + (45 / 30) * 48; clamped to the 24px minimum height.
    expect(third).toHaveStyle({ top: "1416px", height: "24px" });
    // One formatter for every time range in the app (the en-dash helper).
    expect(third).toHaveTextContent("14:45 – 15:00");
  });

  it("highlights only the hovered block", () => {
    renderLayer();

    const [first, second] = screen.getAllByRole("gridcell");
    expect(blockBody(first).style.boxShadow).toBe("none");
    expect(blockBody(second).style.boxShadow).toBe("none");

    fireEvent.mouseEnter(first);
    expect(blockBody(first).style.boxShadow).toContain(
      "var(--color-accent-gold)",
    );
    expect(blockBody(second).style.boxShadow).toBe("none");

    fireEvent.mouseLeave(first);
    expect(blockBody(first).style.boxShadow).toBe("none");
  });

  it("reports accept and reject decisions with the block's index", async () => {
    const onAccept = vi.fn();
    const onReject = vi.fn();
    renderLayer({ onAccept, onReject });

    const [first] = screen.getAllByRole("gridcell");
    fireEvent.mouseEnter(first);
    fireEvent.click(within(first).getByRole("button", { name: "Accept" }));
    expect(onAccept).toHaveBeenCalledWith(0);

    // The accept is single-flight: its round-trip owns the block first.
    await act(async () => {});

    fireEvent.click(within(first).getByRole("button", { name: "Reject" }));
    expect(onReject).toHaveBeenCalledWith(0);
  });

  it("keeps the keyboard affordance on the ghost block", () => {
    const onReject = vi.fn();
    renderLayer({ onReject });

    const [first] = screen.getAllByRole("gridcell");
    fireEvent.keyDown(first, { key: "Delete" });

    expect(onReject).toHaveBeenCalledWith(0);
  });

  it("locks every decision control and glows the block being written", () => {
    renderLayer({ acceptingBlockIndices: [1] });

    const cells = screen.getAllByRole("gridcell");
    // The in-flight block shows its accepting glow instead of the controls; the
    // other blocks keep their controls visible but locked.
    const buttons = screen.getAllByRole("button", {
      name: /^(Accept|Reject)$/,
    });
    expect(buttons).toHaveLength(4);
    for (const button of buttons) expect(button).toBeDisabled();
    expect(blockBody(cells[1]).style.boxShadow).toContain("4px");
    expect(blockBody(cells[0]).style.boxShadow).toBe("none");
  });
});

describe("TimeGrid suggested-plan slot", () => {
  beforeEach(() => mockReducedMotion(true));

  function suggestedPlanSlot(): SuggestedPlanLayerProps {
    return {
      plan,
      blockStatuses: { 0: "pending", 1: "pending", 2: "pending" },
      acceptingBlockIndices: [],
      onAccept: vi.fn(),
      onReject: vi.fn(),
      taskMap,
    };
  }

  it("mounts the layer from the one suggested-plan prop", () => {
    render(
      <DndContext>
        <TimeGrid
          scheduledBlocks={[]}
          gcalEvents={[]}
          selectedDate="2026-05-28"
          suggestedPlan={suggestedPlanSlot()}
        />
      </DndContext>,
    );

    expect(screen.getAllByRole("gridcell")).toHaveLength(3);
    expect(
      screen.getByRole("gridcell", { name: /Write the spec, 09:00 – 09:30/ }),
    ).toBeInTheDocument();
  });

  it("renders no ghost blocks without the slot", () => {
    render(
      <DndContext>
        <TimeGrid
          scheduledBlocks={[]}
          gcalEvents={[]}
          selectedDate="2026-05-28"
        />
      </DndContext>,
    );

    expect(screen.queryAllByRole("gridcell")).toHaveLength(0);
  });
});
