import { describe, expect, it } from "vitest";
import {
  parseDateParam,
  writeDateParam,
  type DateParamPolicy,
} from "./dateParam";

const TODAY = "2026-09-20";
const POLICIES: DateParamPolicy[] = ["allow-future", "clamp-to-today"];

function params(query = ""): URLSearchParams {
  return new URLSearchParams(query);
}

function entries(searchParams: URLSearchParams): Record<string, string> {
  return Object.fromEntries(searchParams);
}

describe("parseDateParam", () => {
  it("falls back to today without a date param", () => {
    expect(parseDateParam(params(), TODAY, "allow-future")).toBe(TODAY);
    expect(parseDateParam(params("from=board"), TODAY, "clamp-to-today")).toBe(
      TODAY,
    );
  });

  it("keeps a real calendar date", () => {
    expect(
      parseDateParam(params("date=2026-09-14"), TODAY, "allow-future"),
    ).toBe("2026-09-14");
    expect(parseDateParam(params(`date=${TODAY}`), TODAY, "allow-future")).toBe(
      TODAY,
    );
  });

  it.each([
    "2026-9-2",
    "20-09-2026",
    "not-a-date",
    "",
    "2026-13-01",
    "2026-02-30",
  ])("falls back to today for the malformed value %j", (raw) => {
    for (const policy of POLICIES) {
      expect(parseDateParam(params(`date=${raw}`), TODAY, policy)).toBe(TODAY);
    }
  });

  it("allows future dates when the page browses ahead", () => {
    expect(
      parseDateParam(params("date=2026-10-01"), TODAY, "allow-future"),
    ).toBe("2026-10-01");
  });

  it("clamps future dates to today when the page cannot show them", () => {
    expect(
      parseDateParam(params("date=2026-10-01"), TODAY, "clamp-to-today"),
    ).toBe(TODAY);
  });

  it("keeps past dates under both policies", () => {
    for (const policy of POLICIES) {
      expect(parseDateParam(params("date=2026-09-14"), TODAY, policy)).toBe(
        "2026-09-14",
      );
    }
  });

  it("leaves every other param untouched", () => {
    const search = params("date=2026-09-14&from=board&slot_id=block-1");

    expect(parseDateParam(search, TODAY, "allow-future")).toBe("2026-09-14");
    expect(entries(search)).toEqual({
      date: "2026-09-14",
      from: "board",
      slot_id: "block-1",
    });
  });
});

describe("writeDateParam", () => {
  it("deletes the date param when today is selected", () => {
    expect(
      entries(
        writeDateParam(params("date=2026-09-14&from=board"), TODAY, TODAY),
      ),
    ).toEqual({ from: "board" });
  });

  it("sets the date param for another day", () => {
    expect(
      entries(writeDateParam(params("from=board"), "2026-09-14", TODAY)),
    ).toEqual({ date: "2026-09-14", from: "board" });
  });

  it("replaces an existing date and keeps the other params", () => {
    expect(
      entries(
        writeDateParam(
          params("date=2026-09-01&from=board&slot_id=block-1"),
          "2026-09-14",
          TODAY,
        ),
      ),
    ).toEqual({
      date: "2026-09-14",
      from: "board",
      slot_id: "block-1",
    });
  });

  it("does not mutate the params it was given", () => {
    const search = params("date=2026-09-14&from=board");

    writeDateParam(search, TODAY, TODAY);

    expect(entries(search)).toEqual({
      date: "2026-09-14",
      from: "board",
    });
  });
});
