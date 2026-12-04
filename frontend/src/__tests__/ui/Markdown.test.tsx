import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Markdown } from "../../ui";

describe("Markdown", () => {
  it("formats bold, italic and code without literal markers", () => {
    const { container } = render(
      <Markdown>{"You focused **45 minutes**, *nice*, run `ls`."}</Markdown>,
    );
    expect(container.querySelector("strong")?.textContent).toBe("45 minutes");
    expect(container.querySelector("em")?.textContent).toBe("nice");
    expect(container.querySelector("code")?.textContent).toBe("ls");
    expect(container.textContent).not.toMatch(/[*`]/);
  });

  it("renders bullet and numbered lists", () => {
    const { container } = render(
      <Markdown>
        {"- **Distractions:** none\n- Sleep\n\n1. one\n2. two"}
      </Markdown>,
    );
    expect(container.querySelectorAll("ul li")).toHaveLength(2);
    expect(container.querySelectorAll("ol li")).toHaveLength(2);
    expect(container.querySelector("ul strong")?.textContent).toBe(
      "Distractions:",
    );
  });

  it("renders a heading as a bold line", () => {
    const { container } = render(<Markdown>{"## Focus\nbody"}</Markdown>);
    expect(container.textContent).not.toContain("#");
    expect(container.querySelector("p.font-semibold")?.textContent).toBe(
      "Focus",
    );
  });

  it("shows HTML as text", () => {
    const { container } = render(
      <Markdown>{"<b>hi</b> <script>alert(1)</script>"}</Markdown>,
    );
    expect(container.querySelector("b, script")).toBeNull();
    expect(screen.getByText(/<b>hi<\/b>/)).toBeTruthy();
  });

  it("keeps plain text line breaks", () => {
    const { container } = render(<Markdown>{"line one\nline two"}</Markdown>);
    expect(container.querySelector("p")?.textContent).toBe(
      "line one\nline two",
    );
  });
});
