import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import type { AxiosAdapter, InternalAxiosRequestConfig } from "axios";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import api from "../../api/client";
import { ConditionNotes } from "../../components/health/ConditionNotes";
import { todayLocalIso } from "../../lib/dates";
import { queryClient } from "../../lib/queryClient";

const { useHealthProfileMock } = vi.hoisted(() => ({
  useHealthProfileMock: vi.fn(),
}));
vi.mock("../../contexts/HealthProfileContext", () => ({
  useHealthProfile: useHealthProfileMock,
}));

const episode = (id: string, start: string, note: string | null) => ({
  id,
  issue_id: "back",
  start_date: start,
  end_date: null,
  severity: 4,
  note,
  created_at: `${start}T08:00:00`,
  updated_at: "",
  attachments: [],
});

let occurrences: ReturnType<typeof episode>[];
let created: unknown[];

const adapter: AxiosAdapter = async (config: InternalAxiosRequestConfig) => {
  const method = (config.method ?? "get").toLowerCase();
  if (method === "post") {
    const body = JSON.parse(config.data as string);
    created.push(body);
    occurrences = [
      ...occurrences,
      episode("added", body.start_date, body.note as string),
    ];
    return {
      data: { status: "saved" },
      status: 201,
      statusText: "Created",
      headers: {},
      config,
    };
  }
  return {
    data: {
      id: "back",
      domain: "physical",
      display_name: "Lower-back pain",
      occurrences,
    },
    status: 200,
    statusText: "OK",
    headers: {},
    config,
  };
};

function renderNotes() {
  return render(
    <QueryClientProvider client={queryClient}>
      <ConditionNotes issueId="back" />
    </QueryClientProvider>,
  );
}

describe("ConditionNotes", () => {
  const original = api.defaults.adapter;
  beforeEach(() => {
    created = [];
    queryClient.clear();
    api.defaults.adapter = adapter;
    useHealthProfileMock.mockReturnValue({
      role: "owner",
      canManageRecords: true,
    });
    occurrences = [
      episode("e1", "2026-11-01", "first"),
      episode("e2", "2026-11-05", "second"),
      episode("e3", "2026-11-10", null),
      episode("e4", "2026-11-15", "fourth"),
      episode("e5", "2026-11-20", "fifth"),
      episode("e6", "2026-11-25", "sixth"),
    ];
  });
  afterEach(() => {
    api.defaults.adapter = original;
  });

  it("shows the latest 3 notes, expands the earlier ones in place and folds back (AC7)", async () => {
    renderNotes();
    const shown = await screen.findAllByTestId("condition-note");
    expect(shown.map((n) => n.textContent)).toEqual([
      expect.stringContaining("sixth"),
      expect.stringContaining("fifth"),
      expect.stringContaining("fourth"),
    ]);
    // An episode with no note is not a note.
    fireEvent.click(screen.getByRole("button", { name: "2 earlier notes" }));
    expect(screen.getAllByTestId("condition-note")).toHaveLength(5);
    fireEvent.click(screen.getByRole("button", { name: "Show fewer" }));
    expect(screen.getAllByTestId("condition-note")).toHaveLength(3);
  });

  it("Add a note creates an episode for today carrying the note, shown first (AC8)", async () => {
    renderNotes();
    await screen.findAllByTestId("condition-note");
    fireEvent.click(screen.getByRole("button", { name: "Add a note" }));
    fireEvent.change(screen.getByLabelText("New note on Lower-back pain"), {
      target: { value: "Eased after stretching" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save note" }));

    await waitFor(() =>
      expect(screen.getAllByTestId("condition-note")[0]).toHaveTextContent(
        "Eased after stretching",
      ),
    );
    expect(created).toEqual([
      {
        domain: "physical",
        issue_id: "back",
        start_date: todayLocalIso(),
        note: "Eased after stretching",
      },
    ]);
  });

  it("offers no Add a note to a view-only viewer", async () => {
    useHealthProfileMock.mockReturnValue({
      role: "viewer",
      canManageRecords: false,
    });
    renderNotes();
    await screen.findAllByTestId("condition-note");
    expect(
      screen.queryByRole("button", { name: "Add a note" }),
    ).not.toBeInTheDocument();
  });
});
