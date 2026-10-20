import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { updateMock, useSettingsMock } = vi.hoisted(() => ({
  updateMock: vi.fn(),
  useSettingsMock: vi.fn(),
}));

vi.mock("../../hooks/useSettings", () => ({
  useSettings: () => useSettingsMock(),
}));

import { ConsentPanel } from "../../components/ConsentPanel";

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
};

function switchFor(name: string) {
  return screen.getByRole("switch", {
    name: `Allow the coach to read ${name}`,
  });
}

describe("ConsentPanel", () => {
  beforeEach(() => {
    updateMock.mockReset();
    updateMock.mockResolvedValue(settings);
    useSettingsMock.mockReturnValue({
      settings,
      loading: false,
      update: updateMock,
    });
  });

  it("lists the four families with their stored consent", () => {
    render(<ConsentPanel />);

    expect(screen.getByText("Journal")).toBeInTheDocument();
    expect(screen.getByText("Calendar and timetable")).toBeInTheDocument();
    expect(screen.getByText("Activity and health")).toBeInTheDocument();
    expect(screen.getByText("Cycle")).toBeInTheDocument();

    expect(switchFor("journal")).toHaveAttribute("aria-checked", "true");
    expect(switchFor("calendar and timetable")).toHaveAttribute(
      "aria-checked",
      "true",
    );
    expect(switchFor("activity and health")).toHaveAttribute(
      "aria-checked",
      "false",
    );
    expect(switchFor("cycle")).toHaveAttribute("aria-checked", "false");
  });

  it("explains that switching off stops new reads and keeps stored data", () => {
    render(<ConsentPanel />);

    expect(
      screen.getByText(/stops new coach reads and signals/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/kept and never deleted/i)).toBeInTheDocument();
  });

  it("persists a single family without sending the others", async () => {
    render(<ConsentPanel />);

    fireEvent.click(switchFor("activity and health"));

    await waitFor(() =>
      expect(updateMock).toHaveBeenCalledWith({
        coach_sources: { activity_health: true },
      }),
    );
  });

  it("persists switching a family off", async () => {
    render(<ConsentPanel />);

    fireEvent.click(switchFor("journal"));

    await waitFor(() =>
      expect(updateMock).toHaveBeenCalledWith({
        coach_sources: { journal: false },
      }),
    );
  });

  it("surfaces a failed save instead of pretending it worked", async () => {
    updateMock.mockRejectedValueOnce(new Error("offline"));
    render(<ConsentPanel />);

    fireEvent.click(switchFor("cycle"));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /could not save/i,
    );
    expect(switchFor("cycle")).toHaveAttribute("aria-checked", "false");
  });
});
