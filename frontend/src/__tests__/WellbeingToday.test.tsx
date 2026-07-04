import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { WellbeingToday } from "../widgets/WellbeingToday";

function renderWidget(data: Record<string, unknown>) {
  return render(
    <MemoryRouter>
      <WellbeingToday data={data} />
    </MemoryRouter>,
  );
}

describe("WellbeingToday", () => {
  it("renders an empty state when has_data is false", () => {
    renderWidget({
      active_seconds: 0,
      opens: 0,
      top_domains: [],
      by_hour: Array(24).fill(0),
      has_data: false,
    });

    expect(screen.getByText(/No browsing tracked today/i)).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /Set up tracking/i }),
    ).toHaveAttribute("href", "/settings");
  });

  it("renders total minutes, sparkline, and top domains when has_data is true", () => {
    const byHour = Array(24).fill(0);
    byHour[9] = 600;
    byHour[14] = 1200;
    renderWidget({
      active_seconds: 4800, // 80 minutes
      opens: 12,
      top_domains: [
        { domain: "reddit.com", category: "social", active_seconds: 2400 },
        {
          domain: "youtube.com",
          category: "entertainment",
          active_seconds: 1500,
        },
        { domain: "nytimes.com", category: "news", active_seconds: 900 },
      ],
      by_hour: byHour,
      has_data: true,
    });

    // 80m → "1h 20m"
    expect(screen.getByText("1h 20m")).toBeInTheDocument();
    expect(screen.getByText("reddit.com")).toBeInTheDocument();
    expect(screen.getByText("youtube.com")).toBeInTheDocument();
    expect(screen.getByText("nytimes.com")).toBeInTheDocument();
    expect(
      screen.getByRole("img", { name: /Browsing activity by hour/i }),
    ).toBeInTheDocument();
  });
});
