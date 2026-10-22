import {
  MutationCache,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, test, vi } from "vitest";
import { Learnings } from "../../pages/Learnings";
import {
  archiveLearning,
  createLearning,
  createLearningEvidence,
  updateLearning,
} from "../../api/learnings";
import { todayLocalIso } from "../../lib/dates";
import type {
  Learning,
  LearningDetail,
  LearningEvidence,
} from "../../types/learnings";

type EvidencePolarity = "followed" | "drifted" | "noticed";

const baseLearning: Learning = {
  id: "learn-1",
  user_id: "user-1",
  title: "Don't put a high bar to start",
  lesson: "A 30 minute start is still useful momentum.",
  trigger_pattern: "Waiting for a perfect 1 hour session.",
  reframe: "Starting small beats skipping.",
  jarvis_reminder: "Suggest a shorter recovery block.",
  tags: ["focus"],
  status: "active",
  evidence_counts: { followed: 1, drifted: 1, noticed: 1 },
  created_at: "2026-07-01T00:00:00",
  updated_at: "2026-07-01T00:00:00",
};

const secondLearning: Learning = {
  ...baseLearning,
  id: "learn-2",
  title: "Keep errands after deep work",
  lesson: "Protect the first work block before context switching.",
  reframe: "Errands can wait until after the main work push.",
  evidence_counts: { followed: 0, drifted: 0, noticed: 0 },
  created_at: "2026-07-02T00:00:00",
  updated_at: "2026-07-02T00:00:00",
};

const baseEvidence: LearningEvidence[] = [
  {
    id: "ev-1",
    learning_id: "learn-1",
    user_id: "user-1",
    input_source_id: null,
    occurred_on: "2026-07-01",
    polarity: "followed" as const,
    summary: "Did 30 minutes and got moving.",
    quote: null,
    created_at: "2026-07-01T00:00:00",
  },
];

let learningsData: Learning[] = [baseLearning];
let detailData: LearningDetail = {
  ...baseLearning,
  evidence: [...baseEvidence],
};
let evidenceCounter = 2;
let detailFailureId: string | null = null;

vi.mock("../../api/learnings", () => ({
  listLearnings: vi.fn(async () => learningsData),
  getLearning: vi.fn(async (id: string) => {
    if (id === detailFailureId) {
      throw new Error(`Failed to load learning: ${id}`);
    }
    if (id === detailData.id) {
      return detailData;
    }
    if (id === secondLearning.id) {
      return { ...secondLearning, evidence: [] };
    }
    throw new Error(`Unknown learning: ${id}`);
  }),
  createLearning: vi.fn(
    async ({ title, lesson }: { title: string; lesson: string }) => {
      const created = {
        ...baseLearning,
        id: "learn-2",
        title,
        lesson,
        reframe: lesson,
        evidence_counts: { followed: 0, drifted: 0, noticed: 0 },
        created_at: "2026-07-02T00:00:00",
        updated_at: "2026-07-02T00:00:00",
      };
      learningsData = [...learningsData, created];
      detailData = { ...created, evidence: [] };
      return created;
    },
  ),
  updateLearning: vi.fn(
    async (
      id: string,
      patch: Partial<{
        title: string;
        lesson: string;
        trigger_pattern?: string | null;
        reframe?: string | null;
        jarvis_reminder?: string | null;
        tags?: string[];
      }>,
    ) => {
      const next = {
        ...detailData,
        ...patch,
        id,
        evidence: detailData.evidence,
        evidence_counts: detailData.evidence_counts,
      } as LearningDetail;
      detailData = next;
      learningsData = learningsData.map((learning) =>
        learning.id === id
          ? {
              ...learning,
              ...patch,
              evidence_counts: next.evidence_counts,
            }
          : learning,
      );
      return next;
    },
  ),
  archiveLearning: vi.fn(async (id: string) => {
    learningsData = learningsData.filter((learning) => learning.id !== id);
    if (detailData.id === id) {
      const next = learningsData[0];
      if (next) {
        detailData = { ...next, evidence: [] };
      }
    }
  }),
  createLearningEvidence: vi.fn(
    async (
      learningId: string,
      payload: {
        occurred_on: string;
        polarity: EvidencePolarity;
        summary: string;
      },
    ) => {
      const created = {
        id: `ev-${evidenceCounter++}`,
        learning_id: learningId,
        user_id: "user-1",
        input_source_id: null,
        occurred_on: payload.occurred_on,
        polarity: payload.polarity,
        summary: payload.summary,
        quote: null,
        created_at: "2026-07-02T00:00:00",
      };
      detailData = {
        ...detailData,
        evidence: [...detailData.evidence, created],
        evidence_counts: {
          ...detailData.evidence_counts,
          [payload.polarity]: detailData.evidence_counts[payload.polarity] + 1,
        },
      };
      learningsData = learningsData.map((learning) =>
        learning.id === learningId
          ? { ...learning, evidence_counts: detailData.evidence_counts }
          : learning,
      );
      return created;
    },
  ),
}));

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
    mutationCache: new MutationCache({
      onSuccess: () => {
        void queryClient.invalidateQueries();
      },
    }),
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <Learnings />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  learningsData = [{ ...baseLearning }];
  detailData = { ...baseLearning, evidence: [...baseEvidence] };
  evidenceCounter = 2;
  detailFailureId = null;
  vi.clearAllMocks();
});

test("renders learning cards and evidence counts", async () => {
  renderPage();
  expect(
    await screen.findByText("Don't put a high bar to start"),
  ).toBeInTheDocument();
  expect(screen.getByText("3 entries")).toBeInTheDocument();
  expect(screen.getByText("Followed 1")).toBeInTheDocument();
  expect(screen.getByText("Drifted 1")).toBeInTheDocument();
  expect(screen.getByText("Noticed 1")).toBeInTheDocument();
});

test("selecting learning shows detail evidence", async () => {
  renderPage();
  fireEvent.click(await screen.findByText("Don't put a high bar to start"));
  expect(
    await screen.findByText("Did 30 minutes and got moving."),
  ).toBeInTheDocument();
  expect(screen.getByText("Jarvis reminder")).toBeInTheDocument();
});

test("manual create uses the in-app form and adds the learning", async () => {
  renderPage();

  fireEvent.click(
    await screen.findByRole("button", { name: "+ New learning" }),
  );
  fireEvent.change(screen.getByLabelText("Title"), {
    target: { value: "Make the first draft smaller" },
  });
  fireEvent.change(screen.getByLabelText("Lesson"), {
    target: { value: "A short draft keeps momentum alive." },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save learning" }));

  await waitFor(() =>
    expect(createLearning).toHaveBeenCalledWith({
      title: "Make the first draft smaller",
      lesson: "A short draft keeps momentum alive.",
    }),
  );
  expect(
    await screen.findAllByText("Make the first draft smaller"),
  ).toHaveLength(2);
});

test("create failure shows an inline error", async () => {
  vi.mocked(createLearning).mockRejectedValueOnce(new Error("boom"));

  renderPage();

  fireEvent.click(
    await screen.findByRole("button", { name: "+ New learning" }),
  );
  fireEvent.change(screen.getByLabelText("Title"), {
    target: { value: "Failing learning" },
  });
  fireEvent.change(screen.getByLabelText("Lesson"), {
    target: { value: "This should fail." },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save learning" }));

  expect(
    await screen.findByText("Could not save learning."),
  ).toBeInTheDocument();
});

test("archiving the selected learning falls back to the empty state", async () => {
  renderPage();

  fireEvent.click(await screen.findByText("Don't put a high bar to start"));
  fireEvent.click(await screen.findByRole("button", { name: "Archive" }));

  await waitFor(() => expect(archiveLearning).toHaveBeenCalledWith("learn-1"));
  expect(await screen.findByText("No learnings yet")).toBeInTheDocument();
});

test("editing the selected learning saves changes in place", async () => {
  renderPage();

  fireEvent.click(await screen.findByText("Don't put a high bar to start"));
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  fireEvent.change(screen.getByLabelText("Title"), {
    target: { value: "Start smaller and sooner" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

  await waitFor(() =>
    expect(updateLearning).toHaveBeenCalledWith("learn-1", {
      title: "Start smaller and sooner",
      lesson: "A 30 minute start is still useful momentum.",
      trigger_pattern: "Waiting for a perfect 1 hour session.",
      reframe: "Starting small beats skipping.",
      jarvis_reminder: "Suggest a shorter recovery block.",
      tags: ["focus"],
    }),
  );
  expect(await screen.findAllByText("Start smaller and sooner")).toHaveLength(
    2,
  );
});

test("edit failure shows an inline error", async () => {
  vi.mocked(updateLearning).mockRejectedValueOnce(new Error("boom"));

  renderPage();

  fireEvent.click(await screen.findByText("Don't put a high bar to start"));
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  fireEvent.change(screen.getByLabelText("Title"), {
    target: { value: "New title that fails" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

  expect(
    await screen.findByText("Could not save changes."),
  ).toBeInTheDocument();
});

test("each evidence column can add new evidence", async () => {
  renderPage();
  fireEvent.click(await screen.findByText("Don't put a high bar to start"));

  const cases: Array<{
    button: string;
    polarity: EvidencePolarity;
    date: string;
    summary: string;
  }> = [
    {
      button: "Add followed evidence",
      polarity: "followed",
      date: "2026-07-02",
      summary: "Started with a 20 minute block anyway.",
    },
    {
      button: "Add drifted evidence",
      polarity: "drifted",
      date: "2026-07-03",
      summary: "Kept waiting for the perfect hour and skipped.",
    },
    {
      button: "Add noticed evidence",
      polarity: "noticed",
      date: "2026-07-04",
      summary: "Caught myself raising the bar before starting.",
    },
  ];

  for (const item of cases) {
    fireEvent.click(screen.getByRole("button", { name: item.button }));
    const occurredOnInput = screen.getByLabelText("Occurred on");
    expect(occurredOnInput).toHaveValue(todayLocalIso());
    fireEvent.change(occurredOnInput, {
      target: { value: item.date },
    });
    fireEvent.change(screen.getByLabelText("Summary"), {
      target: { value: item.summary },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save evidence" }));

    await waitFor(() =>
      expect(createLearningEvidence).toHaveBeenCalledWith("learn-1", {
        occurred_on: item.date,
        polarity: item.polarity,
        summary: item.summary,
        quote: null,
        input_source_id: null,
      }),
    );
    expect(await screen.findByText(item.summary)).toBeInTheDocument();
  }
});

test("switching selected learnings resets evidence draft state", async () => {
  learningsData = [{ ...baseLearning }, { ...secondLearning }];
  detailData = { ...baseLearning, evidence: [...baseEvidence] };
  vi.mocked(createLearningEvidence).mockClear();

  renderPage();

  fireEvent.click(await screen.findByText("Don't put a high bar to start"));
  fireEvent.click(
    screen.getByRole("button", { name: "Add followed evidence" }),
  );
  fireEvent.change(screen.getByLabelText("Summary"), {
    target: { value: "Draft that should not leak." },
  });

  fireEvent.click(screen.getByText("Keep errands after deep work"));
  await screen.findByText(
    "Protect the first work block before context switching.",
  );

  expect(
    screen.queryByDisplayValue("Draft that should not leak."),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Save evidence" }),
  ).not.toBeInTheDocument();
});

test("detail loading failures show an error and retry path", async () => {
  learningsData = [{ ...baseLearning }, { ...secondLearning }];
  detailFailureId = secondLearning.id;

  renderPage();

  fireEvent.click(await screen.findByText("Keep errands after deep work"));

  expect(
    await screen.findByText("Could not load the selected learning."),
  ).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
});
