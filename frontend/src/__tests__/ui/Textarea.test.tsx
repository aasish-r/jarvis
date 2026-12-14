import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Button, Textarea } from "../../ui";

// jsdom has no layout: content height is faked as 24px per line.
function fakeLayout() {
  return vi
    .spyOn(HTMLTextAreaElement.prototype, "scrollHeight", "get")
    .mockImplementation(function (this: HTMLTextAreaElement) {
      return this.value.split("\n").length * 24;
    });
}

function Composer() {
  const [draft, setDraft] = useState("");
  return (
    <>
      <Textarea
        aria-label="Message"
        rows={1}
        grow
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
      />
      <Button onClick={() => setDraft("")}>Send</Button>
    </>
  );
}

describe("Textarea grow", () => {
  afterEach(() => vi.restoreAllMocks());

  it("grows with the text and shrinks back when cleared", () => {
    fakeLayout();
    render(<Composer />);
    const box = screen.getByLabelText<HTMLTextAreaElement>("Message");
    expect(box.style.height).toBe("24px");

    fireEvent.change(box, { target: { value: "one\ntwo\nthree\nfour" } });
    expect(box.style.height).toBe("96px");

    fireEvent.click(screen.getByText("Send"));
    expect(box.style.height).toBe("24px");
  });

  it("leaves the height alone without grow", () => {
    fakeLayout();
    render(<Textarea aria-label="Note" defaultValue={"a\nb\nc"} />);
    expect(
      screen.getByLabelText<HTMLTextAreaElement>("Note").style.height,
    ).toBe("");
  });
});
