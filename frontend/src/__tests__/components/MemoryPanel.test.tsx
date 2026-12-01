import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Memory } from "../../types/memories";
import { hideRevealedSecret } from "../../hooks/useRevealedSecret";
import { ConfirmProvider, ToastProvider } from "../../ui";

const {
  useMemoriesMock,
  setEnabledMock,
  clearAllMock,
  updateMock,
  forgetMock,
  refetchMock,
  replacePrivateMock,
  restoreMock,
  revealMock,
} = vi.hoisted(() => ({
  useMemoriesMock: vi.fn(),
  setEnabledMock: vi.fn(),
  clearAllMock: vi.fn(),
  updateMock: vi.fn(),
  forgetMock: vi.fn(),
  refetchMock: vi.fn(),
  replacePrivateMock: vi.fn(),
  restoreMock: vi.fn(),
  revealMock: vi.fn(),
}));

vi.mock("../../api/memories", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api/memories")>()),
  revealPrivateFact: (id: string) => revealMock(id),
}));

vi.mock("../../hooks/useMemories", () => ({
  useMemories: () => useMemoriesMock(),
}));

import { MemoryPanel } from "../../components/MemoryPanel";

const MEMORIES: Memory[] = [
  {
    id: "m1",
    domain: "looked_up",
    kind: "fact",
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
    domain: "planning",
    kind: "fact",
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
    restore: restoreMock,
    replacePrivate: replacePrivateMock,
    clearAll: clearAllMock,
    setEnabled: setEnabledMock,
  };
}

function renderPanel() {
  render(
    <ToastProvider>
      <ConfirmProvider>
        <MemoryPanel />
      </ConfirmProvider>
    </ToastProvider>,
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
    replacePrivateMock.mockReset();
    replacePrivateMock.mockResolvedValue({});
    restoreMock.mockReset();
    restoreMock.mockResolvedValue({});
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

    expect(screen.getByText("Looked up")).toBeInTheDocument();
    expect(screen.getByText("Planning")).toBeInTheDocument();
    expect(
      screen.getByText("Used when Jarvis plans or schedules"),
    ).toBeInTheDocument();
    expect(screen.queryByText("Everywhere")).not.toBeInTheDocument();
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
      domain: "money",
      kind: "fact",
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

  it("moves a memory by picking another group in Edit", async () => {
    renderPanel();

    fireEvent.click(screen.getByTestId("memory-action-edit-m1"));
    fireEvent.change(screen.getByTestId("memory-edit-domain-m1"), {
      target: { value: "everywhere" },
    });
    fireEvent.click(screen.getByTestId("memory-action-save-m1"));

    await waitFor(() =>
      expect(updateMock).toHaveBeenCalledWith("m1", {
        text: "Arjun is my brother. He lives in Pune and visits for Diwali.",
        domain: "everywhere",
      }),
    );
  });

  it("shows the server's refusal when Everywhere is full", async () => {
    const message =
      "Everywhere already holds 8 memories; move one to another group first.";
    updateMock.mockRejectedValueOnce(new Error(message));
    renderPanel();

    fireEvent.click(screen.getByTestId("memory-action-edit-m1"));
    fireEvent.change(screen.getByTestId("memory-edit-domain-m1"), {
      target: { value: "everywhere" },
    });
    fireEvent.click(screen.getByTestId("memory-action-save-m1"));

    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.getByTestId("memory-edit-input-m1")).toBeInTheDocument();
  });

  it("runs the inline forget write outside the conversation", async () => {
    renderPanel();

    fireEvent.click(screen.getByTestId("memory-action-forget-m2"));

    await waitFor(() => expect(forgetMock).toHaveBeenCalledWith("m2"));
  });

  describe("private facts (#543)", () => {
    const PRIVATE: Memory[] = [
      {
        id: "p1",
        domain: "looked_up",
        kind: "private",
        text: "Date of birth",
        category: "private",
        schedule: null,
        source: "user_stated",
        status: "active",
        created_at: "2026-10-12T12:00:00Z",
        updated_at: "2026-10-12T12:00:00Z",
        next_occurrence: null,
        private: {
          field: "date_of_birth",
          scope: null,
          scope_label: "Date of birth",
          set: true,
        },
      },
      {
        id: "p2",
        domain: "looked_up",
        kind: "private",
        text: "HDFC card ending 1234",
        category: "private",
        schedule: null,
        source: "user_stated",
        status: "active",
        created_at: "2026-10-12T12:00:00Z",
        updated_at: "2026-10-12T12:00:00Z",
        next_occurrence: null,
        private: {
          field: "card_last4",
          scope: "acc-1",
          scope_label: "HDFC card ending 1234",
          set: true,
        },
      },
    ];

    beforeEach(() => {
      mockMemories({
        memories: [...MEMORIES, ...PRIVATE],
        total: MEMORIES.length + PRIVATE.length,
      });
    });

    it("lists each private fact by name with its value hidden", () => {
      renderPanel();
      const group = screen.getByTestId("private-facts");
      expect(within(group).getByText("Date of birth · hidden")).toBeVisible();
      expect(
        within(group).getByText("HDFC card ending 1234 · hidden"),
      ).toBeVisible();
      expect(
        within(group).getAllByRole("button", { name: /^Replace / }),
      ).toHaveLength(2);
      expect(
        within(group).getAllByRole("button", { name: /^Forget / }),
      ).toHaveLength(2);
    });

    it("replaces a value through a masked input, then clears it", async () => {
      renderPanel();
      fireEvent.click(
        screen.getByRole("button", { name: "Replace Date of birth" }),
      );
      const input = screen.getByLabelText("New Date of birth");
      expect(input).toHaveAttribute("type", "password");
      expect(input).toHaveAttribute("autocomplete", "off");
      fireEvent.change(input, { target: { value: "1990-04-02" } });
      fireEvent.click(screen.getByRole("button", { name: "Save" }));
      await waitFor(() =>
        expect(replacePrivateMock).toHaveBeenCalledWith({
          field: "date_of_birth",
          scope: null,
          value: "1990-04-02",
        }),
      );
      await waitFor(() =>
        expect(screen.queryByLabelText("New Date of birth")).toBeNull(),
      );
      expect(screen.queryByDisplayValue("1990-04-02")).toBeNull();
    });

    it("keeps a failed replace quiet about the value", async () => {
      replacePrivateMock.mockRejectedValue(new Error("boom 1990-04-02"));
      renderPanel();
      fireEvent.click(
        screen.getByRole("button", { name: "Replace HDFC card ending 1234" }),
      );
      fireEvent.change(screen.getByLabelText("New HDFC card ending 1234"), {
        target: { value: "5678" },
      });
      fireEvent.click(screen.getByRole("button", { name: "Save" }));
      expect(
        await screen.findByText("That didn't save. Try again."),
      ).toBeVisible();
      expect(replacePrivateMock).toHaveBeenCalledWith({
        field: "card_last4",
        scope: "acc-1",
        value: "5678",
      });
      expect(document.body).not.toHaveTextContent("5678");
    });

    it("forgets a private fact and offers undo", async () => {
      renderPanel();
      fireEvent.click(
        screen.getByRole("button", { name: "Forget Date of birth" }),
      );
      await waitFor(() => expect(forgetMock).toHaveBeenCalledWith("p1"));
      fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
      await waitFor(() => expect(restoreMock).toHaveBeenCalledWith("p1"));
    });

    describe("show on tap (#547)", () => {
      const VALUES: Record<string, string> = {
        p1: "1990-04-02", // pragma: allowlist secret
        p2: "1234", // pragma: allowlist secret
      };

      beforeEach(() => {
        revealMock.mockReset();
        revealMock.mockImplementation(async (id: string) => VALUES[id]);
      });

      afterEach(() => {
        vi.useRealTimers();
        hideRevealedSecret();
      });

      it("shows a value in place of hidden, then Hide hides it", async () => {
        renderPanel();
        expect(document.body).not.toHaveTextContent("1990-04-02");
        fireEvent.click(
          screen.getByRole("button", { name: "Show Date of birth" }),
        );
        expect(
          await screen.findByText("Date of birth · 1990-04-02"),
        ).toBeVisible();
        expect(screen.getByText("Hides in 30 s")).toBeVisible();
        fireEvent.click(
          screen.getByRole("button", { name: "Hide Date of birth" }),
        );
        expect(screen.getByText("Date of birth · hidden")).toBeVisible();
        expect(document.body).not.toHaveTextContent("1990-04-02");
      });

      it("hides the shown value when another is shown", async () => {
        renderPanel();
        fireEvent.click(
          screen.getByRole("button", { name: "Show Date of birth" }),
        );
        await screen.findByText("Date of birth · 1990-04-02");
        fireEvent.click(
          screen.getByRole("button", { name: "Show HDFC card ending 1234" }),
        );
        await screen.findByText("HDFC card ending 1234 · 1234");
        expect(screen.getByText("Date of birth · hidden")).toBeVisible();
      });

      it("hides after 30 seconds and loads again on the next Show", async () => {
        vi.useFakeTimers();
        renderPanel();
        const show = () =>
          act(async () => {
            fireEvent.click(
              screen.getByRole("button", { name: "Show Date of birth" }),
            );
          });
        await show();
        expect(screen.getByText("Date of birth · 1990-04-02")).toBeVisible();
        act(() => {
          vi.advanceTimersByTime(30_000);
        });
        expect(screen.getByText("Date of birth · hidden")).toBeVisible();
        await show();
        expect(screen.getByText("Date of birth · 1990-04-02")).toBeVisible();
        expect(revealMock).toHaveBeenCalledTimes(2);
      });

      it("says so when the value can't be shown", async () => {
        revealMock.mockRejectedValue(new Error("boom"));
        renderPanel();
        fireEvent.click(
          screen.getByRole("button", { name: "Show Date of birth" }),
        );
        expect(
          await screen.findByText("Couldn't show that. Try again."),
        ).toBeVisible();
      });

      it("hides a shown value while replacing it", async () => {
        renderPanel();
        fireEvent.click(
          screen.getByRole("button", { name: "Show Date of birth" }),
        );
        await screen.findByText("Date of birth · 1990-04-02");
        fireEvent.click(
          screen.getByRole("button", { name: "Replace Date of birth" }),
        );
        expect(screen.getByText("Date of birth · hidden")).toBeVisible();
      });
    });

    it("never offers an edit on a private fact", () => {
      renderPanel();
      const group = screen.getByTestId("private-facts");
      expect(within(group).queryByRole("button", { name: /edit/i })).toBeNull();
    });
  });
});
