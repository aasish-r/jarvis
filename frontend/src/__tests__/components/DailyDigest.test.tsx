import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { mutateMock, useDigestMock } = vi.hoisted(() => ({
  mutateMock: vi.fn(),
  useDigestMock: vi.fn(),
}));

vi.mock("../../hooks/useCoaching", () => ({
  useDigest: () => useDigestMock(),
  useDigestAnswer: () => ({ mutate: mutateMock, isPending: false }),
}));

import { DailyDigest } from "../../components/DailyDigest";

const digest = {
  date: "2026-10-20",
  cap: 3,
  items: [
    {
      id: "item-1",
      kind: "free_block_offer",
      statement: "You have a free hour tomorrow afternoon.",
      question: "Want to use it?",
      status: "pending" as const,
      carried_from: null,
      answer_reason: null,
    },
    {
      id: "item-2",
      kind: "drop_reason_mix",
      statement: "5 of the last 8 misses said work got heavy.",
      question: "Is the plan sized for this month?",
      status: "pending" as const,
      carried_from: "2026-10-19",
      answer_reason: null,
    },
  ],
};

describe("DailyDigest", () => {
  beforeEach(() => {
    mutateMock.mockReset();
    useDigestMock.mockReturnValue({ data: digest });
  });

  it("renders at most the server's items with their sample-size wording", () => {
    render(<DailyDigest date="2026-10-20" />);
    expect(
      screen.getByText("You have a free hour tomorrow afternoon."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("5 of the last 8 misses said work got heavy."),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Carried over from 2026-10-19/),
    ).toBeInTheDocument();
  });

  it("answers Done in one tap without a reason", () => {
    render(<DailyDigest date="2026-10-20" />);
    fireEvent.click(screen.getAllByRole("button", { name: "Done" })[0]);
    expect(mutateMock).toHaveBeenCalledWith({
      itemId: "item-1",
      outcome: "done",
    });
  });

  it("asks for a reason before Dropped", async () => {
    render(<DailyDigest date="2026-10-20" />);
    fireEvent.click(screen.getAllByRole("button", { name: "Dropped" })[0]);
    fireEvent.click(
      await screen.findByRole("radio", { name: /Things changed/ }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(mutateMock).toHaveBeenCalledWith(
        expect.objectContaining({
          itemId: "item-1",
          outcome: "dropped",
          reason: "context-changed",
        }),
      ),
    );
  });

  it("offers no Moved answer", () => {
    render(<DailyDigest date="2026-10-20" />);

    expect(screen.queryByRole("button", { name: "Moved" })).toBeNull();
  });

  it("renders nothing when the digest is empty", () => {
    useDigestMock.mockReturnValue({
      data: { date: "2026-10-20", cap: 3, items: [] },
    });
    const { container } = render(<DailyDigest date="2026-10-20" />);
    expect(container).toBeEmptyDOMElement();
  });
});
