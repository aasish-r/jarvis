import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { Limitations } from "../../pages/Limitations";
import { closeLimitation, listLimitations } from "../../api/limitations";
import type { Limitation } from "../../types/limitations";

vi.mock("../../api/limitations", () => ({
  listLimitations: vi.fn(),
  closeLimitation: vi.fn(),
}));

const limitations: Limitation[] = [
  {
    id: "lim-1",
    intent: "log a meal from the conversation",
    normalized_intent: "log meal conversation",
    capability_key: "nutrition.log_meal",
    count: 3,
    status: "open",
    first_seen_at: "2026-09-01T10:00:00",
    last_seen_at: "2026-09-10T10:00:00",
    closed_at: null,
  },
  {
    id: "lim-2",
    intent: "play my podcast",
    normalized_intent: "play podcast",
    capability_key: null,
    count: 1,
    status: "open",
    first_seen_at: "2026-09-05T10:00:00",
    last_seen_at: "2026-09-05T10:00:00",
    closed_at: null,
  },
];

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <Limitations />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.mocked(listLimitations).mockReset();
  vi.mocked(closeLimitation).mockReset();
  vi.mocked(listLimitations).mockResolvedValue(limitations);
  vi.mocked(closeLimitation).mockResolvedValue({
    ...limitations[0],
    status: "closed",
    closed_at: "2026-09-11T10:00:00",
  });
});

test("lists limitations with their frequency and capability key", async () => {
  renderPage();

  expect(
    await screen.findByText("log a meal from the conversation"),
  ).toBeInTheDocument();
  expect(screen.getByText("3×")).toBeInTheDocument();
  expect(screen.getByText("nutrition.log_meal")).toBeInTheDocument();
  expect(screen.getByText("play my podcast")).toBeInTheDocument();
});

test("closing a limitation calls the API", async () => {
  renderPage();

  const closeButtons = await screen.findAllByRole("button", { name: "Close" });
  fireEvent.click(closeButtons[0]);

  await waitFor(() => {
    expect(closeLimitation).toHaveBeenCalledWith("lim-1");
  });
});
