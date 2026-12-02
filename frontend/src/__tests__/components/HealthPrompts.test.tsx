import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const page = vi.hoisted(() => ({
  prompts: [] as { text: string; kind: string; tip_key: string | null }[],
}));

vi.mock("../../api/healthPage", () => ({
  getHealthPage: vi.fn(async () => ({ prompts: page.prompts })),
  placeHealthCard: vi.fn(),
}));

import { getHealthPage } from "../../api/healthPage";
import { HealthPrompts } from "../../components/HealthPrompts";

function renderPrompts(onPick = vi.fn(), url = "/health") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <MemoryRouter initialEntries={[url]}>
      <QueryClientProvider client={client}>
        <HealthPrompts onPick={onPick} />
      </QueryClientProvider>
    </MemoryRouter>,
  );
  return onPick;
}

describe("HealthPrompts", () => {
  beforeEach(() => {
    page.prompts = [
      { text: "Log today's weight", kind: "prompt", tip_key: null },
      { text: "How did you sleep?", kind: "prompt", tip_key: null },
      { text: "Try a Health Connect sync", kind: "tip", tip_key: "sync" },
      { text: "A fourth one", kind: "prompt", tip_key: null },
    ];
  });

  it("shows at most three prompts", async () => {
    renderPrompts();
    expect(await screen.findByText("Log today's weight")).toBeInTheDocument();
    expect(screen.getByText("Try a Health Connect sync")).toBeInTheDocument();
    expect(screen.queryByText("A fourth one")).not.toBeInTheDocument();
  });

  it("hands the tapped prompt's text to the composer", async () => {
    const onPick = renderPrompts();
    fireEvent.click(await screen.findByText("How did you sleep?"));
    expect(onPick).toHaveBeenCalledWith("How did you sleep?");
  });

  it("renders nothing when there are no prompts", async () => {
    page.prompts = [];
    renderPrompts();
    await Promise.resolve();
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
  });

  it("shows none, and asks for none, while a shared record is open", async () => {
    vi.mocked(getHealthPage).mockClear();
    renderPrompts(vi.fn(), "/health?profile=partner-1");
    await Promise.resolve();
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
    expect(getHealthPage).not.toHaveBeenCalled();
  });
});
