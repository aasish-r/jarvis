import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { CaptureCard } from "../../components/finance/CaptureCard";

describe("CaptureCard", () => {
  it("explains what the phone captures and where it waits", () => {
    render(<CaptureCard />);

    expect(screen.getByText("Capture")).toBeInTheDocument();
    expect(screen.getByText("Phone")).toBeInTheDocument();
    expect(
      screen.getByText(/allowlisted bank and UPI notifications/),
    ).toBeInTheDocument();
    expect(screen.getByText(/can also read bank SMS/)).toBeInTheDocument();
    expect(
      screen.getByText(/Staged spends wait in the Review strip/),
    ).toBeInTheDocument();
  });

  it("is honest that the web page cannot see phone pairing", () => {
    render(<CaptureCard />);

    expect(
      screen.getByText(/can't see whether your phone is paired/),
    ).toBeInTheDocument();
  });

  it("has no Gmail or connection controls", () => {
    render(<CaptureCard />);

    expect(screen.queryByText(/Gmail/i)).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByText(/Connect|Reconnect|Disconnect/)).toBeNull();
  });
});
