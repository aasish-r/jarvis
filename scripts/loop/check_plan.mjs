#!/usr/bin/env node
// Check plan.waves of <mission-dir>/mission.json (zero dependencies).
// Usage: node scripts/loop/check_plan.mjs <mission-dir>
// Exit 0 clean, 1 problems found, 2 usage error or unreadable JSON.
// Tests: node --test "scripts/loop/*.test.mjs"
import { readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const MODELS = ["opus", "sonnet", "haiku"];
const RUNNER = /^(cloud|local|lead:[a-z0-9]+(-[a-z0-9]+)*)$/;
const STATUSES = ["pending", "running", "blocked", "done", "fail", "skip"];

const norm = (p) => String(p).replaceAll("\\", "/").replace(/^(\.\/)+/, "").replace(/\/+$/, "");
const isStr = (v) => typeof v === "string" && v.trim() !== "";

// Glob overlap. Each entry has a literal prefix (up to the first glob char). Two
// entries overlap when one's prefix covers the other's at a segment boundary,
// or one's glob matches the other's literal text. A glob-free entry also covers
// everything under it (it may name a directory).
function parse(path) {
  const p = norm(path);
  const g = p.search(/[*?[]/);
  return { path: p, glob: g !== -1, prefix: g === -1 ? p : p.slice(0, g) };
}
// Segment-boundary prefix: "src/foo" covers "src/foo" and "src/foo/x", not "src/foobar".
const within = (child, dir) => dir === "" || child === dir || child.startsWith(dir + "/");

function toRegex(p) {
  let re = "";
  for (let i = 0; i < p.length; i++) {
    const c = p[i];
    if (c === "*" && p[i + 1] === "*") {
      i++;
      if (p[i + 1] === "/") {
        i++;
        re += "(?:.*/)?";
      } else re += ".*";
    } else if (c === "*") re += "[^/]*";
    else if (c === "?") re += "[^/]";
    else re += c.replace(/[.+^$\{}()|[\]\\]/g, "\\$&");
  }
  return new RegExp("^" + re + "(?:/.*)?$");
}

function overlaps(a, b) {
  const x = parse(a), y = parse(b);
  if (x.path === y.path) return true;
  // One side's literal text matched by the other's glob.
  if (x.glob && toRegex(x.path).test(y.path)) return true;
  if (y.glob && toRegex(y.path).test(x.path)) return true;
  // A glob-free entry covers everything under it.
  if (!x.glob && within(y.path, x.path)) return true;
  if (!y.glob && within(x.path, y.path)) return true;
  // Literal prefixes of two globs nest at a segment boundary.
  if (x.glob && y.glob) return within(x.prefix.replace(/\/[^/]*$/, ""), y.prefix.replace(/\/[^/]*$/, "")) || within(y.prefix.replace(/\/[^/]*$/, ""), x.prefix.replace(/\/[^/]*$/, ""));
  // Glob vs literal file: the glob's prefix (dir part) must cover the literal.
  const [g, l] = x.glob ? [x, y] : [y, x];
  return l.path.startsWith(g.prefix) && toRegex(g.path).test(l.path);
}

export function checkPlan(mission) {
  const waves = mission?.plan?.waves;
  if (!Array.isArray(waves) || waves.length === 0) return ["no plan.waves"];
  const problems = [];
  const wave = new Map(); // task id -> wave number

  for (const w of waves) {
    for (const t of w.tasks ?? []) {
      const id = t.id ?? "(no id)";
      if (!isStr(t.id)) problems.push(`wave ${w.n}: a task has no id`);
      else if (wave.has(t.id)) problems.push(`${id}: duplicate task id (also in wave ${wave.get(t.id)})`);
      else wave.set(t.id, w.n);

      for (const f of ["title", "done_when"]) if (!isStr(t[f])) problems.push(`${id}: missing ${f}`);
      if (!MODELS.includes(t.model)) problems.push(`${id}: invalid model "${t.model}" (want ${MODELS.join("|")})`);
      if (!RUNNER.test(t.runner ?? "")) problems.push(`${id}: invalid runner "${t.runner}" (want cloud, local or lead:<name>)`);
      // Cloud is the default runner (docs/agents/loop.md › Runners): local must say why.
      if (t.runner === "local" && !isStr(t.local_because)) problems.push(`${id}: runner local needs local_because (cloud is the default)`);
      if (!STATUSES.includes(t.status)) problems.push(`${id}: invalid status "${t.status}"`);
      if (!Array.isArray(t.owns) || t.owns.length === 0) problems.push(`${id}: owns must be a non-empty list`);
    }
  }

  for (const w of waves) {
    const tasks = (w.tasks ?? []).filter((t) => Array.isArray(t.owns));
    for (let i = 0; i < tasks.length; i++) {
      for (let j = i + 1; j < tasks.length; j++) {
        for (const a of tasks[i].owns) {
          for (const b of tasks[j].owns) {
            if (overlaps(a, b)) problems.push(`wave ${w.n}: ${tasks[i].id} and ${tasks[j].id} both own ${norm(a)} / ${norm(b)}`);
          }
        }
      }
    }
    for (const t of w.tasks ?? []) {
      for (const d of t.depends ?? []) {
        if (!wave.has(d)) problems.push(`${t.id}: depends on unknown task ${d}`);
        else if (wave.get(d) === w.n) problems.push(`${t.id}: depends on ${d}, which is in the same wave ${w.n} (must be an earlier wave)`);
        else if (wave.get(d) > w.n) problems.push(`${t.id}: depends on ${d}, which is in a later wave ${wave.get(d)} (must be an earlier wave)`);
      }
    }
  }
  return problems;
}

function main() {
  const dir = process.argv[2];
  if (!dir) {
    console.error("usage: node scripts/loop/check_plan.mjs <mission-dir>");
    process.exit(2);
  }
  let mission;
  try {
    mission = JSON.parse(readFileSync(join(resolve(dir), "mission.json"), "utf8"));
  } catch (e) {
    console.error(`error: cannot read mission.json: ${e.message}`);
    process.exit(2);
  }
  const problems = checkPlan(mission);
  if (problems.length) {
    for (const p of problems) console.log(p);
    process.exit(1);
  }
  const waves = mission.plan.waves;
  const tasks = waves.reduce((n, w) => n + (w.tasks?.length ?? 0), 0);
  console.log(`OK: ${waves.length} waves, ${tasks} tasks`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) main();
