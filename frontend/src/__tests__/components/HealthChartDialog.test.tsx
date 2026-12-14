import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { HealthCard } from "../../components/health/HealthCard";
import { getWeightSeries } from "../../api/fitness";
import type { HealthCardData } from "../../types/healthPage";

vi.mock("../../api/fitness", () => ({
  getWeightSeries: vi.fn(),
  getMeals: vi.fn(),
  getDashboard: vi.fn(),
}));

const pt = (x: string, y: number) => ({
  x,
  y,
  row: null,
  col: null,
  highlight: false,
});

const card: HealthCardData = {
  key: "weight",
  kind: "weight",
  title: "Weight",
  value: "72.4 kg",
  sentence: null,
  chart: {
    form: "line",
    range_label: "30 days",
    points: [pt("2026-12-01", 73), pt("2026-12-13", 72.4)],
    target: 70,
    unit: "kg",
  },
  footer: [],
  empty_line: null,
  chip: null,
  pinned: false,
  needs_attention: false,
  last_activity: null,
  goal: {
    id: "g",
    name: "Get to 70 kg",
    progress: "1.7 of 4.1 kg lost",
    pace: "behind",
    habits: [],
  },
};

function renderCard(day?: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <HealthCard card={card} day={day} />
    </QueryClientProvider>,
  );
}

describe("Health chart dialog", () => {
  beforeEach(() => {
    vi.mocked(getWeightSeries).mockImplementation(async (window) => ({
      window,
      points: [
        { date: "2026-12-12", weight_kg: 72.6, ma7: 72.8 },
        { date: "2026-12-13", weight_kg: 72.4, ma7: 72.7 },
      ],
    }));
  });

  it("opens from a click or Enter with a range control, the goal pace and no Open large button; Escape closes it (AC3)", async () => {
    renderCard();
    expect(
      screen.queryByRole("button", { name: /open large/i }),
    ).not.toBeInTheDocument();
    fireEvent.keyDown(screen.getByRole("button", { name: /Weight chart/ }), {
      key: "Enter",
    });
    const dialog = await screen.findByRole("dialog", { name: "Weight" });
    expect(dialog).toBeVisible();
    for (const label of ["30 days", "90 days", "1 year"]) {
      expect(screen.getByRole("button", { name: label })).toBeInTheDocument();
    }
    expect(screen.getByTestId("goal-pace")).toHaveTextContent(
      "Get to 70 kg: 1.7 of 4.1 kg lost, behind pace",
    );
    fireEvent.click(screen.getByRole("button", { name: "90 days" }));
    await waitFor(() => expect(getWeightSeries).toHaveBeenCalledWith("90d"));
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  });

  it("opens from a click", async () => {
    renderCard();
    fireEvent.click(screen.getByRole("button", { name: /Weight chart/ }));
    expect(await screen.findByRole("dialog", { name: "Weight" })).toBeVisible();
  });

  it("marks the picked day in the large chart too", async () => {
    renderCard("2026-12-12");
    fireEvent.click(screen.getByRole("button", { name: /Weight chart/ }));
    const dialog = await screen.findByRole("dialog", { name: "Weight" });
    await waitFor(() => {
      const dots = Array.from(dialog.querySelectorAll("circle"));
      expect(dots.map((c) => c.getAttribute("class"))).toEqual([
        expect.stringContaining("umber"),
        expect.stringContaining("gold"),
      ]);
    });
  });
});
