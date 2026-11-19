import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { checkPlan } from "./check_plan.mjs";

const task = (id, over = {}) => ({
  id, title: `Task ${id}`, model: "sonnet", runner: "cloud",
  owns: [`src/${id}.ts`], done_when: "tests pass", status: "pending", ...over,
});
const plan = (...waves) => ({ plan: { waves: waves.map((tasks, n) => ({ n, tasks })) } });
const has = (problems, re) => problems.some((p) => re.test(p));

test("clean plan passes", () => {
  assert.deepEqual(checkPlan(plan([task("T1")], [task("T2", { depends: ["T1"] }), task("T3")])), []);
});

test("missing plan is a problem", () => {
  assert.deepEqual(checkPlan({}), ["no plan.waves"]);
  assert.deepEqual(checkPlan(plan()), ["no plan.waves"]);
});

test("** prefix overlaps files and nested globs in the same wave", () => {
  const p = checkPlan(plan([
    task("T1", { owns: ["frontend/src/**"] }),
    task("T2", { owns: ["./frontend/src/App.tsx"] }),
    task("T3", { owns: ["frontend/src/**/x.ts"] }),
  ]));
  assert.ok(has(p, /wave 0: T1 and T2 both own frontend\/src\/\*\* \/ frontend\/src\/App\.tsx/));
  assert.ok(has(p, /T1 and T3/));
});

test("sibling prefix srcx does not overlap src/**", () => {
  assert.deepEqual(checkPlan(plan([
    task("T1", { owns: ["frontend/src/**"] }),
    task("T2", { owns: ["frontend/srcx/a.ts"] }),
  ])), []);
});

test("exact duplicate file overlaps", () => {
  const p = checkPlan(plan([task("T1", { owns: ["a/b.py"] }), task("T2", { owns: ["a\\b.py/"] })]));
  assert.ok(has(p, /wave 0: T1 and T2 both own a\/b\.py/));
});

test("overlap across different waves is fine", () => {
  assert.deepEqual(checkPlan(plan([task("T1", { owns: ["a.ts"] })], [task("T2", { owns: ["a.ts"] })])), []);
});

test("missing done_when", () => {
  assert.ok(has(checkPlan(plan([task("T1", { done_when: "" })])), /T1: missing done_when/));
});

test("missing or empty owns", () => {
  assert.ok(has(checkPlan(plan([task("T1", { owns: [] })])), /T1: owns must be a non-empty/));
  const t = task("T2"); delete t.owns;
  assert.ok(has(checkPlan(plan([t])), /T2: owns must be a non-empty/));
});

test("invalid model, runner and duplicate id", () => {
  const p = checkPlan(plan([task("T1", { model: "gpt", runner: "lead:Bad" })], [task("T1")]));
  assert.ok(has(p, /invalid model/));
  assert.ok(has(p, /invalid runner/));
  assert.ok(has(p, /duplicate task id/));
});

test("local runner needs local_because; cloud and leads do not", () => {
  assert.ok(has(checkPlan(plan([task("T1", { runner: "local" })])), /T1: runner local needs local_because/));
  assert.ok(has(checkPlan(plan([task("T1", { runner: "local", local_because: " " })])), /local_because/));
  assert.deepEqual(checkPlan(plan([task("T1", { runner: "local", local_because: "needs staging SSH" })])), []);
  assert.deepEqual(checkPlan(plan([task("T1", { runner: "lead:ui" })])), []);
});

test("dependency on a later wave", () => {
  assert.ok(has(checkPlan(plan([task("T1", { depends: ["T2"] })], [task("T2")])), /T1: depends on T2, which is in a later wave 1/));
});

test("dependency on the same wave", () => {
  assert.ok(has(checkPlan(plan([task("T1"), task("T2", { depends: ["T1"] })])), /T2: depends on T1, which is in the same wave 0/));
});

test("unknown dependency", () => {
  assert.ok(has(checkPlan(plan([task("T1", { depends: ["T9"] })])), /T1: depends on unknown task T9/));
});

test("example.mission.json: no overlap or field problems", () => {
  const ex = JSON.parse(readFileSync(new URL("./example.mission.json", import.meta.url), "utf8"));
  const p = checkPlan(ex);
  assert.ok(!has(p, /both own/), p.join("\n"));
  assert.ok(!has(p, /missing|invalid|duplicate|unknown/), p.join("\n"));
});

test("glob overlap is checked properly", () => {
  const pair = (a, b) => checkPlan(plan([task("T1", { owns: [a] }), task("T2", { owns: [b] })]));
  assert.ok(has(pair("backend/app/*.py", "backend/app/x.py"), /both own/));
  assert.ok(has(pair("backend/app/domains/tasks", "backend/app/domains/tasks/x.py"), /both own/));
  assert.ok(has(pair("src/foo**", "src/foobar/x"), /both own/));
  assert.deepEqual(pair("src/a/**", "src/b/x"), []);
  assert.deepEqual(pair("backend/app/*.py", "backend/app/sub/x.py"), []);
});
