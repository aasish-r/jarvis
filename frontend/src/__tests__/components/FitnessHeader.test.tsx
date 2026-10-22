import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FitnessHeader } from "../../components/FitnessHeader";

describe("FitnessHeader", () => {
  it("renders the Physical shell without legacy tabs", () => {
    render(<FitnessHeader />);
    expect(
      screen.getByRole("heading", { name: "Physical" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /^mental$/i }),
    ).not.toBeInTheDocument();
  });
});
