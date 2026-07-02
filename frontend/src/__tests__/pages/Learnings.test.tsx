import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { test, vi } from "vitest";
import { Learnings } from "../../pages/Learnings";

vi.mock("../../api/learnings", () => ({
  listLearnings: vi.fn(async () => [
    {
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
    },
  ]),
  getLearning: vi.fn(async () => ({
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
  })),
  createLearning: vi.fn(),
  updateLearning: vi.fn(),
  archiveLearning: vi.fn(),
  createLearningEvidence: vi.fn(),
}));

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <Learnings />
    </QueryClientProvider>,
  );
}

test("renders learning cards and evidence counts", async () => {
  renderPage();
  expect(
    await screen.findByText("Don't put a high bar to start"),
  ).toBeInTheDocument();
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
