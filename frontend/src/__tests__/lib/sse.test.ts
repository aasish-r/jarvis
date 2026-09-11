import { describe, expect, it } from "vitest";
import { parseSseFrame } from "../../lib/sse";

describe("parseSseFrame", () => {
  it("parses a token event", () => {
    expect(
      parseSseFrame('event: token\ndata: {"type":"token","text":"hello"}'),
    ).toEqual({ type: "token", text: "hello" });
  });

  it("parses a done event", () => {
    expect(
      parseSseFrame('event: done\ndata: {"type":"done","message_id":"m1"}'),
    ).toEqual({ type: "done", message_id: "m1" });
  });

  it("parses an error event", () => {
    expect(
      parseSseFrame('event: error\ndata: {"type":"error","message":"boom"}'),
    ).toEqual({ type: "error", message: "boom" });
  });

  it("parses a thinking event with no data", () => {
    expect(parseSseFrame("event: thinking\ndata: {}")).toEqual({
      type: "thinking",
    });
  });

  it("returns null for unknown event names", () => {
    expect(parseSseFrame("event: heartbeat\ndata: {}")).toBeNull();
  });

  it("returns null when the data payload is not JSON", () => {
    expect(parseSseFrame("event: token\ndata: not-json")).toBeNull();
  });

  it("joins multiple data lines with newlines", () => {
    expect(
      parseSseFrame('event: token\ndata: {"type":"token",\ndata: "text":"hi"}'),
    ).toEqual({ type: "token", text: "hi" });
  });
});
