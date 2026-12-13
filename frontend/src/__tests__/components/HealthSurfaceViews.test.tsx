import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { HealthSurfaceViews } from "../../components/health/HealthSurfaceViews";
import type { SurfaceItem } from "../../hooks/useHealthSurfaceStub";
import { ToastProvider } from "../../ui";

vi.mock("../../hooks/useWeightSeries", () => ({
  useWeightSeries: () => ({
    data: { window: "30d", points: [] },
    isLoading: false,
  }),
}));

const item: SurfaceItem = {
  id: "s1",
  view_id: "fitness.weight_trend",
  props: { window: "30d" },
};

function renderViews(
  onRemove = vi.fn(async () => {}),
  onRestore = vi.fn(async () => {}),
) {
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <HealthSurfaceViews
          items={[item]}
          onRemove={onRemove}
          onRestore={onRestore}
        />
      </ToastProvider>
    </QueryClientProvider>,
  );
  return { onRemove, onRestore };
}

describe("Health surface views", () => {
  it("renders an added view with Remove from Health, and Undo puts it back (AC9)", async () => {
    const { onRemove, onRestore } = renderViews();
    expect(screen.getByTestId("weight-trend-view")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove from Health" }));
    await waitFor(() => expect(onRemove).toHaveBeenCalledWith("s1"));
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    expect(onRestore).toHaveBeenCalledWith(item);
  });

  it("says plainly when the removal fails and keeps the view", async () => {
    renderViews(vi.fn(async () => Promise.reject(new Error("500"))));
    fireEvent.click(screen.getByRole("button", { name: "Remove from Health" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Couldn’t remove it. It is still on Health.",
    );
    expect(screen.getByTestId("weight-trend-view")).toBeInTheDocument();
  });
});
