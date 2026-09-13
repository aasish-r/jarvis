import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Today } from "../../pages/Today";

describe("Today", () => {
  it("is empty because the app shell owns the Conversation host", () => {
    const { container } = render(<Today />);
    expect(container).toBeEmptyDOMElement();
  });
});
