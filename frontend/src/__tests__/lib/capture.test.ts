import { afterEach, describe, expect, it } from "vitest";
import { readGmailCallbackNotice } from "../../lib/capture";

describe("readGmailCallbackNotice", () => {
  const originalUrl = window.location.href;

  afterEach(() => {
    window.history.pushState({}, "", originalUrl);
  });

  it("acknowledges a completed Gmail connection", () => {
    window.history.pushState({}, "", "/money?gmail=connected");
    expect(readGmailCallbackNotice()).toBe(
      "Gmail connected. The next sync will pick up labelled alerts.",
    );
  });

  it("says quietly when the connection failed", () => {
    window.history.pushState({}, "", "/money?gmail=error&reason=invalid_state");
    expect(readGmailCallbackNotice()).toBe(
      "Gmail wasn't connected. Nothing changed.",
    );
  });

  it("stays silent for an ordinary Money visit", () => {
    window.history.pushState({}, "", "/money");
    expect(readGmailCallbackNotice()).toBeNull();
  });
});
