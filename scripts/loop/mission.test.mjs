import { test } from "node:test";
import assert from "node:assert/strict";
import { cpSync, mkdtempSync, readFileSync, existsSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { run, utcNow } from "./mission.mjs";
import { validateMission } from "./render_mission.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const NOW = "2026-11-19T20:00:00Z";

// A fresh copy of the example mission (and its evidence) in a temp folder.
function missionDir(t) {
  const dir = mkdtempSync(join(tmpdir(), "mission-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  cpSync(join(here, "example.mission.json"), join(dir, "mission.json"));
  cpSync(join(here, "example-evidence"), join(dir, "example-evidence"), { recursive: true });
  return dir;
}
const read = (dir) => JSON.parse(readFileSync(join(dir, "mission.json"), "utf8"));

test("the example mission is valid", () => {
  const m = JSON.parse(readFileSync(join(here, "example.mission.json"), "utf8"));
  assert.deepEqual(validateMission(m), { errors: [], warnings: [] });
});

test("log prepends a stamped entry, bumps updated and renders", (t) => {
  const dir = missionDir(t);
  const r = run(["log", dir, "The Assistant's Pane shows \"Goals\" now"], NOW);
  assert.equal(r.code, 0, r.err.join("\n"));
  const m = read(dir);
  assert.deepEqual(m.log[0], { at: NOW, text: "The Assistant's Pane shows \"Goals\" now" });
  assert.equal(m.updated, NOW);
  assert.ok(existsSync(join(dir, "mission.html")));
  assert.match(readFileSync(join(dir, "mission.html"), "utf8"), /Assistant's Pane/);
});

test("stage, gate, summary and ask/clear-ask", (t) => {
  const dir = missionDir(t);
  assert.equal(run(["stage", dir, "ship"], NOW).code, 0);
  assert.equal(run(["gate", dir, "ship", "approved"], NOW).code, 0);
  assert.equal(run(["summary", dir, "Shipped."], NOW).code, 0);
  assert.equal(run(["clear-ask", dir], NOW).code, 0);
  assert.equal(run(["ask", dir, "Ship it?", "--rec", "Yes, it's ready", "--option", "Ship", "--option", "Wait"], NOW).code, 0);
  const m = read(dir);
  assert.equal(m.stage, "ship");
  assert.equal(m.gates.ship, "approved");
  assert.equal(m.summary, "Shipped.");
  assert.deepEqual(m.needs_owner, [{ question: "Ship it?", options: ["Ship", "Wait"], recommendation: "Yes, it's ready" }]);
});

test("task sets status, branch and note", (t) => {
  const dir = missionDir(t);
  const r = run(["task", dir, "T3", "done", "--branch", "claude/t3", "--note", "answered"], NOW);
  assert.equal(r.code, 0, r.err.join("\n"));
  const t3 = read(dir).plan.waves[1].tasks.find((x) => x.id === "T3");
  assert.deepEqual([t3.status, t3.branch, t3.note], ["done", "claude/t3", "answered"]);
});

test("scenario sets status and notes, adds or replaces evidence", (t) => {
  const dir = missionDir(t);
  const r = run([
    "scenario", dir, "S4", "pass", "--notes", "Empty state shows",
    "--evidence", "example-evidence/s4-empty-state.png::Empty state",
    "--evidence", "evidence/s4-new.jpg",
  ], NOW);
  assert.equal(r.code, 0, r.err.join("\n"));
  const s4 = read(dir).tests.scenarios.find((x) => x.id === "S4");
  assert.equal(s4.status, "pass");
  assert.equal(s4.notes, "Empty state shows");
  assert.deepEqual(s4.evidence, [
    { path: "example-evidence/s4-empty-state.png", caption: "Empty state" },
    { path: "evidence/s4-new.jpg" },
  ]);
  assert.ok(r.err.some((l) => /evidence file not found/.test(l)), "missing image is a warning, not an error");
});

test("doc adds a page, then updates its status", (t) => {
  const dir = missionDir(t);
  assert.equal(run(["doc", dir, "docs-site/goals", "pending"], NOW).code, 2, "a new page needs --change");
  assert.equal(run(["doc", dir, "docs-site/goals", "pending", "--change", "Describe the goal dialog"], NOW).code, 0);
  assert.equal(run(["doc", dir, "docs-site/goals", "done"], NOW).code, 0);
  assert.equal(run(["doc", dir, "docs-site/goals", "finished"], NOW).code, 1);
  const docs = read(dir).docs;
  assert.deepEqual(docs.at(-1), { page: "docs-site/goals", change: "Describe the goal dialog", status: "done" });
});

test("an invalid result is rejected and nothing is written", (t) => {
  const dir = missionDir(t);
  const before = readFileSync(join(dir, "mission.json"), "utf8");
  for (const argv of [["stage", dir, "done"], ["gate", dir, "plan", "maybe"], ["task", dir, "T2", "finished"], ["scenario", dir, "S1", "done"]]) {
    const r = run(argv, NOW);
    assert.equal(r.code, 1, argv.join(" "));
    assert.ok(r.err.some((l) => /must be one of/.test(l)), r.err.join("\n"));
  }
  assert.equal(readFileSync(join(dir, "mission.json"), "utf8"), before);
});

test("unknown ids exit 1, usage errors exit 2", (t) => {
  const dir = missionDir(t);
  assert.equal(run(["task", dir, "T99", "done"], NOW).code, 1);
  assert.equal(run(["scenario", dir, "S99", "pass"], NOW).code, 1);
  assert.equal(run(["frobnicate", dir], NOW).code, 2);
  assert.equal(run(["gate", dir, "deploy", "approved"], NOW).code, 2);
  assert.equal(run(["log", dir], NOW).code, 2);
  assert.equal(run(["task", dir, "T2", "done", "--colour", "red"], NOW).code, 2);
  assert.equal(run(["log"], NOW).code, 2);
  assert.equal(run(["log", join(dir, "missing"), "x"], NOW).code, 2);
});

test("utcNow is second-precision UTC", () => {
  assert.match(utcNow(), /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/);
});

test("CLI stamps the real time end to end", (t) => {
  const dir = missionDir(t);
  const before = Date.now();
  const r = spawnSync(process.execPath, [join(here, "mission.mjs"), "log", dir, "It's live"], { encoding: "utf8" });
  assert.equal(r.status, 0, r.stderr);
  const m = read(dir);
  assert.equal(m.log[0].text, "It's live");
  assert.ok(Date.parse(m.updated) >= Math.floor(before / 1000) * 1000);
  assert.equal(m.updated, m.log[0].at);
});
