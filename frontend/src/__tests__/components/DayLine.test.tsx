import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DayLineText } from "../../components/DayLine";
import type { DayLine } from "../../types/coaching";

const line: DayLine = {
  date: "2026-10-20",
  as_of: "2026-10-20T18:00:00",
  line: "2 done · 1 moved · free 15:00–17:00",
  segments: [],
  zero: false,
};

describe("DayLineText", () => {
  it("renders the server's line verbatim", () => {
    render(<DayLineText line={line} />);
    expect(screen.getByTestId("coaching-day-line")).toHaveTextContent(
      "2 done · 1 moved · free 15:00–17:00",
    );
  });

  it("hides entirely at zero", () => {
    render(<DayLineText line={{ ...line, line: null, zero: true }} />);
    expect(screen.queryByTestId("coaching-day-line")).not.toBeInTheDocument();
  });

  it("hides when there is no read", () => {
    render(<DayLineText line={null} />);
    expect(screen.queryByTestId("coaching-day-line")).not.toBeInTheDocument();
  });
});
