import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Memory } from "../../types/memories";
import { ConfirmProvider } from "../../ui";

const {
  useMemoriesMock,
  setEnabledMock,
  clearAllMock,
  updateMock,
  forgetMock,
  refetchMock,
} = vi.hoisted(() => ({
  useMemoriesMock: vi.fn(),
  setEnabledMock: vi.fn(),
  clearAllMock: vi.fn(),
  updateMock: vi.fn(),
  forgetMock: vi.fn(),
  refetchMock: vi.fn(),
}));

vi.mock("../../hooks/useMemories", () => ({
  useMemories: () => useMemoriesMock(),
}));

import { MemoryPanel } from "../../components/MemoryPanel";

const MEMORIES: Memory[] = [
  {
    id: "m1",
    text: "Arjun is my brother. He lives in Pune and visits for Diwali.",
    category: "person",
    schedule: null,
    source: "journal_extracted",
    status: "active",
    created_at: "2026-10-03T12:00:00Z",
    updated_at: "2026-10-03T12:00:00Z",
    next_occurrence: null,
  },
  {
    id: "m2",
    text: "The maid comes Tuesdays and Fridays, around 10:00.",
    category: "schedule",
    schedule: { weekdays: [1, 4], time: "10:00" },
    source: "user_stated",
    status: "active",
    created_at: "2026-10-12T12:00:00Z",
    updated_at: "2026-10-12T12:00:00Z",
    next_occurrence: "2026-10-28T10:00:00+05:30",
  },
];

function mockMemories(
  overrides: Partial<ReturnType<typeof defaultState>> = {},
) {
  useMemoriesMock.mockReturnValue({ ...defaultState(), ...overrides });
}

function defaultState() {
  return {
    memories: MEMORIES,
    total: MEMORIES.length,
    enabled: true,
    loading: false,
    isError: false,
    refetch: refetchMock,
    update: updateMock,
    forget: forgetMock,
    clearAll: clearAllMock,
    setEnabled: setEnabledMock,
  };
}

function renderPanel() {
  render(
    <ConfirmProvider>
      <MemoryPanel />
    </ConfirmProvider>,
  );
}

describe("MemoryPanel", () => {
  beforeEach(() => {
    useMemoriesMock.mockReset();
    setEnabledMock.mockReset();
    setEnabledMock.mockResolvedValue(undefined);
    clearAllMock.mockReset();
    clearAllMock.mockResolvedValue(undefined);
    updateMock.mockReset();
    updateMock.mockResolvedValue({});
    forgetMock.mockReset();
    forgetMock.mockResolvedValue(undefined);
    refetchMock.mockReset();
    mockMemories();
  });

  it("frames the section with its label, heading, count, and helper copy", () => {
    renderPanel();

    expect(screen.getByText("Memory")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "What Jarvis knows" }),
    ).toBeInTheDocument();
    expect(screen.getByText("2 things")).toBeInTheDocument();
    expect(
      screen.getByText(/Facts and preferences Jarvis has picked up/i),
    ).toBeInTheDocument();
  });

  it("renders the grouped list with formatted provenance and next occurrence", () => {
    renderPanel();

    expect(screen.getByText("People & home")).toBeInTheDocument();
    expect(screen.getByText("Rhythms & schedules")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Arjun is my brother. He lives in Pune and visits for Diwali.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Learned from your journal · 3 Oct"),
    ).toBeInTheDocument();
    expect(screen.getByText("You told me · 12 Oct")).toBeInTheDocument();
    expect(screen.getByText("Next: Wed 28 Oct, 10:00")).toBeInTheDocument();
  });

  it("shows a value from a purchase comment under Money with its provenance", () => {
    const money: Memory = {
      id: "m3",
      text: "Willing to pay ~2× usual for special-occasion clothing",
      category: "money",
      schedule: null,
      source: "finance_note",
      status: "active",
      created_at: "2026-10-20T12:00:00Z",
      updated_at: "2026-10-20T12:00:00Z",
      next_occurrence: null,
    };
    mockMemories({ memories: [...MEMORIES, money], total: 3 });
    renderPanel();

    expect(screen.getByText("Money")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Willing to pay ~2× usual for special-occasion clothing",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText("From a purchase comment · 20 Oct"),
    ).toBeInTheDocument();
  });

  it("binds the learning switch to memory_enabled and persists the flip", async () => {
    renderPanel();

    const toggle = screen.getByRole("switch", {
      name: "Let Jarvis remember things from our conversations",
    });
    expect(toggle).toHaveAttribute("aria-checked", "true");

    fireEvent.click(toggle);

    await waitFor(() => expect(setEnabledMock).toHaveBeenCalledWith(false));
  });

  it("reflects the paused state without hiding the existing facts", () => {
    mockMemories({ enabled: false });
    renderPanel();

    expect(
      screen.getByRole("switch", {
        name: "Let Jarvis remember things from our conversations",
      }),
    ).toHaveAttribute("aria-checked", "false");
    expect(screen.getByText(/Memory is paused/i)).toBeInTheDocument();
    expect(
      screen.getByText(
        "Arjun is my brother. He lives in Pune and visits for Diwali.",
      ),
    ).toBeInTheDocument();
  });

  it("shows the day-one empty state and hides the destructive row", () => {
    mockMemories({ memories: [], total: 0 });
    renderPanel();

    expect(screen.getByText("0 things")).toBeInTheDocument();
    expect(screen.getByText(/Nothing yet/i)).toBeInTheDocument();
    expect(
      screen.getByText(/the maid comes Tuesdays and Fridays/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/I hate morning meetings/i)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Forget everything" }),
    ).not.toBeInTheDocument();
  });

  it("forgets everything only after the confirmation card is accepted", async () => {
    renderPanel();

    expect(
      screen.getByText("Remove all 2 facts. This can't be undone."),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Forget everything" }));

    const dialog = screen.getByRole("dialog");
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Forget everything" }),
    );

    await waitFor(() => expect(clearAllMock).toHaveBeenCalledTimes(1));
  });

  it("leaves every fact alone when the confirmation is cancelled", async () => {
    renderPanel();

    fireEvent.click(screen.getByRole("button", { name: "Forget everything" }));
    fireEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "Cancel",
      }),
    );

    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(clearAllMock).not.toHaveBeenCalled();
  });

  it("runs the inline edit write outside the conversation", async () => {
    renderPanel();

    fireEvent.click(screen.getByTestId("memory-action-edit-m1"));
    fireEvent.change(screen.getByTestId("memory-edit-input-m1"), {
      target: { value: "Arjun is my brother, in Pune." },
    });
    fireEvent.click(screen.getByTestId("memory-action-save-m1"));

    await waitFor(() =>
      expect(updateMock).toHaveBeenCalledWith("m1", {
        text: "Arjun is my brother, in Pune.",
      }),
    );
  });

  it("runs the inline forget write outside the conversation", async () => {
    renderPanel();

    fireEvent.click(screen.getByTestId("memory-action-forget-m2"));

    await waitFor(() => expect(forgetMock).toHaveBeenCalledWith("m2"));
  });
});
