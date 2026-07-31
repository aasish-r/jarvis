import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import api from "../../api/client";
import { Today } from "../../pages/Today";

vi.mock("../../api/client", () => ({
  default: { get: vi.fn() },
}));
vi.mock("../../hooks/useGCalConnection", () => ({
  useGCalConnection: () => ({ data: undefined }),
}));

describe("Today", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-07-27T12:00:00"));
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("renders Today without requesting narration", () => {
    render(<Today />);

    expect(screen.getByText(/Monday/i)).toBeInTheDocument();
    expect(api.get).not.toHaveBeenCalled();
  });
});
