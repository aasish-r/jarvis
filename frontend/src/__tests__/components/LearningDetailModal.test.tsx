import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  archiveLearning,
  createLearningEvidence,
  getLearning,
  updateLearning,
} from "../../api/learnings";
import { LearningDetailModal } from "../../components/LearningDetailModal";
import type { LearningDetail } from "../../types/learnings";

vi.mock("../../api/learnings", () => ({
  getLearning: vi.fn(),
  updateLearning: vi.fn(),
  archiveLearning: vi.fn(),
  createLearningEvidence: vi.fn(),
}));

const detail: LearningDetail = {
  id: "learn-1",
  user_id: "user-1",
  title: "Don't put a high bar to start",
  lesson: "A 30 minute start is still useful momentum.",
  trigger_pattern: "Waiting for a perfect 1 hour session.",
  reframe: "Starting small beats skipping.",
  jarvis_reminder: "Suggest a shorter recovery block.",
  tags: ["focus"],
  status: "active",
  evidence_counts: { followed: 1, drifted: 0, noticed: 0 },
  created_at: "2026-07-01T00:00:00",
  updated_at: "2026-07-01T00:00:00",
  evidence: [
    {
      id: "ev-1",
      learning_id: "learn-1",
      user_id: "user-1",
      input_source_id: null,
      occurred_on: "2026-07-01",
      polarity: "followed",
      summary: "Did 30 minutes and got moving.",
      quote: null,
      created_at: "2026-07-01T00:00:00",
    },
  ],
};

function renderModal(onClose = vi.fn(), onChanged = vi.fn()) {
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <LearningDetailModal
        learningId="learn-1"
        onClose={onClose}
        onChanged={onChanged}
      />
    </QueryClientProvider>,
  );
  return { onClose, onChanged };
}

describe("LearningDetailModal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(getLearning).mockResolvedValue(detail);
    vi.mocked(updateLearning).mockResolvedValue(detail);
    vi.mocked(createLearningEvidence).mockResolvedValue(detail.evidence[0]);
    vi.mocked(archiveLearning).mockResolvedValue(undefined);
  });

  it("renders the fetched learning's title, lesson and dated evidence", async () => {
    renderModal();

    expect(
      await screen.findByRole("heading", {
        name: "Don't put a high bar to start",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("A 30 minute start is still useful momentum."),
    ).toBeInTheDocument();
    expect(screen.getByText("2026-07-01:")).toBeInTheDocument();
    expect(
      screen.getByText("Did 30 minutes and got moving."),
    ).toBeInTheDocument();
    expect(getLearning).toHaveBeenCalledWith("learn-1");
  });

  it("is a scrollable dialog that closes on Escape", async () => {
    const { onClose } = renderModal();
    await screen.findByRole("heading", {
      name: "Don't put a high bar to start",
    });

    const dialog = screen.getByRole("dialog", { name: "Learning details" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(
      screen.getByRole("heading", { name: "Learning" }),
    ).toBeInTheDocument();
    // The panel is tall, so the modal body is the scroll container.
    expect(dialog).toHaveClass("overflow-y-auto");

    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("closes from the modal's close button", async () => {
    const { onClose } = renderModal();
    await screen.findByRole("heading", {
      name: "Don't put a high bar to start",
    });

    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("shows a quiet error with a Close action when the read fails", async () => {
    vi.mocked(getLearning).mockRejectedValue(new Error("404"));
    const { onClose } = renderModal();

    expect(
      await screen.findByText(
        "Could not load this learning. It may have been archived.",
      ),
    ).toBeInTheDocument();
    // The quiet body action is distinct from the header's ✕ icon button.
    const close = screen.getByText("Close");
    expect(close).toBeInTheDocument();

    fireEvent.click(close);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("archives the learning, reports the write, and closes the modal", async () => {
    const { onClose, onChanged } = renderModal();
    await screen.findByRole("heading", {
      name: "Don't put a high bar to start",
    });

    fireEvent.click(screen.getByRole("button", { name: "Archive" }));

    await waitFor(() =>
      expect(archiveLearning).toHaveBeenCalledWith("learn-1"),
    );
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
  });

  it("reports an evidence write without closing the modal", async () => {
    const { onClose, onChanged } = renderModal();
    await screen.findByRole("heading", {
      name: "Don't put a high bar to start",
    });

    fireEvent.click(
      screen.getByRole("button", { name: "Add followed evidence" }),
    );
    fireEvent.change(screen.getByLabelText("Occurred on"), {
      target: { value: "2026-07-02" },
    });
    fireEvent.change(screen.getByLabelText("Summary"), {
      target: { value: "Started before coffee again." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save evidence" }));

    await waitFor(() =>
      expect(createLearningEvidence).toHaveBeenCalledWith(
        "learn-1",
        expect.objectContaining({
          occurred_on: "2026-07-02",
          polarity: "followed",
          summary: "Started before coffee again.",
        }),
      ),
    );
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
    expect(onClose).not.toHaveBeenCalled();
  });
});
