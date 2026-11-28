import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { JournalPrompts } from "../../components/JournalPrompts";

const prompts = [
  {
    id: "p1",
    source: "coach" as const,
    kind: "stale_task",
    question: 'Did "Call the dentist" get done?',
  },
  {
    id: "p2",
    source: "coach" as const,
    kind: "sleep",
    question: "How did the 11pm–6am sleep window go?",
  },
];

describe("JournalPrompts", () => {
  it("shows questions that name their subject, without Done/Dropped", () => {
    render(<JournalPrompts prompts={prompts} onPick={vi.fn()} />);
    expect(screen.getByText(/Call the dentist/)).toBeInTheDocument();
    expect(screen.getByText(/sleep window/)).toBeInTheDocument();
    expect(screen.queryByText("Done")).not.toBeInTheDocument();
    expect(screen.queryByText("Dropped")).not.toBeInTheDocument();
    expect(screen.queryByText(/Carried over/)).not.toBeInTheDocument();
  });

  it("hands the tapped prompt to the page", () => {
    const onPick = vi.fn();
    render(<JournalPrompts prompts={prompts} onPick={onPick} />);
    fireEvent.click(screen.getByText(/sleep window/));
    expect(onPick).toHaveBeenCalledWith(prompts[1]);
  });

  it("renders nothing when there are no prompts", () => {
    const { container } = render(
      <JournalPrompts prompts={[]} onPick={vi.fn()} />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
