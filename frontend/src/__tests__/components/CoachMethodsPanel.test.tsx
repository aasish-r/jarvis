import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { updateMock, useSettingsMock } = vi.hoisted(() => ({
  updateMock: vi.fn(),
  useSettingsMock: vi.fn(),
}));

vi.mock("../../hooks/useSettings", () => ({
  useSettings: () => useSettingsMock(),
}));

import { CoachMethodsPanel } from "../../components/CoachMethodsPanel";

const settings = {
  id: "settings-1",
  push_level: 3,
  show_planner_setup: true,
  coach_sources: {
    journal: true,
    calendar_timetable: true,
    activity_health: false,
    cycle: false,
  },
  coach_methods: {
    anchor_if_then: true,
    smallest_step: true,
    obstacle_contrast: true,
    coping_plan: false,
    fresh_start: true,
  },
};

describe("CoachMethodsPanel", () => {
  beforeEach(() => {
    updateMock.mockReset();
    updateMock.mockResolvedValue(settings);
    useSettingsMock.mockReturnValue({
      settings,
      loading: false,
      update: updateMock,
    });
  });

  it("shows the five optional methods with their stored state", () => {
    render(<CoachMethodsPanel />);
    expect(screen.getByRole("switch", { name: "Anchor it" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    expect(
      screen.getByRole("switch", { name: "Plan for the bad day" }),
    ).toHaveAttribute("aria-checked", "false");
    expect(screen.getByRole("switch", { name: "Start fresh" })).toBeEnabled();
  });

  it("switches one method off without touching the others", async () => {
    render(<CoachMethodsPanel />);
    fireEvent.click(screen.getByRole("switch", { name: "Anchor it" }));
    await waitFor(() =>
      expect(updateMock).toHaveBeenCalledWith({
        coach_methods: { anchor_if_then: false },
      }),
    );
  });

  it("shows the core rules as non-negotiable text, not switches", () => {
    render(<CoachMethodsPanel />);
    expect(screen.getByText("Always true")).toBeInTheDocument();
    expect(screen.getByText("Ask, don't prescribe.")).toBeInTheDocument();
    expect(screen.getByText("No shame mechanics.")).toBeInTheDocument();
    expect(
      screen.queryByRole("switch", { name: "Ask, don't prescribe." }),
    ).not.toBeInTheDocument();
  });

  it("changes the global directness level", async () => {
    render(<CoachMethodsPanel />);
    fireEvent.change(screen.getByLabelText("Directness"), {
      target: { value: "2" },
    });
    await waitFor(() =>
      expect(updateMock).toHaveBeenCalledWith({ push_level: 2 }),
    );
  });
});
