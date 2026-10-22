import { describe, expect, it } from "vitest";
import { parseSseFrame } from "../../lib/sse";

describe("parseSseFrame", () => {
  it("parses a token event", () => {
    expect(
      parseSseFrame('event: token\ndata: {"type":"token","text":"hello"}'),
    ).toEqual({ type: "token", text: "hello" });
  });

  it("parses a reset event", () => {
    expect(parseSseFrame('event: reset\ndata: {"type":"reset"}')).toEqual({
      type: "reset",
    });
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

  it("parses a view event carrying a View Reference", () => {
    const frame = [
      "event: view",
      'data: {"type":"view","view":{"component_id":"tasks.list","title":"Task list","params":{"tasks":[]}}}',
    ].join("\n");

    expect(parseSseFrame(frame)).toEqual({
      type: "view",
      view: {
        component_id: "tasks.list",
        title: "Task list",
        params: { tasks: [] },
      },
    });
  });

  it("returns null for a view event without a view payload", () => {
    expect(parseSseFrame("event: view\ndata: {}")).toBeNull();
  });

  it("parses a data_changed event carrying declared effects", () => {
    const frame = [
      "event: data_changed",
      'data: {"type":"data_changed","effects":["dayPlan:2026-09-16","tasks"]}',
    ].join("\n");

    expect(parseSseFrame(frame)).toEqual({
      type: "data_changed",
      effects: ["dayPlan:2026-09-16", "tasks"],
    });
  });

  it("drops non-string entries from a data_changed payload", () => {
    const frame = [
      "event: data_changed",
      'data: {"type":"data_changed","effects":["tasks",3,null]}',
    ].join("\n");

    expect(parseSseFrame(frame)).toEqual({
      type: "data_changed",
      effects: ["tasks"],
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
