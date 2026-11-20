#!/usr/bin/env node
// Update <mission-dir>/mission.json from the command line, then re-render mission.html (zero dependencies).
// Every command stamps the real UTC time into `updated`, validates with the renderer's rules and
// writes nothing if the result is invalid. Text comes from argv, so quotes and apostrophes are safe.
//
//   node scripts/loop/mission.mjs log <dir> "<text>"
//   node scripts/loop/mission.mjs stage <dir> <shape|plan|build|verify|ship|shipped>
//   node scripts/loop/mission.mjs gate <dir> <brief|plan|ship> <pending|approved>
//   node scripts/loop/mission.mjs ask <dir> "<question>" [--rec "<text>"] [--option "<o>"]...
//   node scripts/loop/mission.mjs clear-ask <dir>
//   node scripts/loop/mission.mjs task <dir> <Tn> <status> [--branch <b>] [--note <n>]
//   node scripts/loop/mission.mjs scenario <dir> <Sn> <status> [--notes <n>] [--evidence <path>[::<caption>]]...
//   node scripts/loop/mission.mjs doc <dir> <page> <pending|done|skip> [--change "<text>"]
//   node scripts/loop/mission.mjs summary <dir> "<text>"
//
// Exit 0 done, 1 invalid result or unknown id, 2 usage error.
// Tests: node --test "scripts/loop/*.test.mjs"
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { validateMission, renderMission } from "./render_mission.mjs";

export const USAGE = `usage: node scripts/loop/mission.mjs <command> <mission-dir> ...
  log <dir> "<text>"
  stage <dir> <stage>
  gate <dir> brief|plan|ship pending|approved
  ask <dir> "<question>" [--rec "<text>"] [--option "<o>"]...
  clear-ask <dir>
  task <dir> <Tn> <status> [--branch <b>] [--note <n>]
  scenario <dir> <Sn> <status> [--notes <n>] [--evidence <path>[::<caption>]]...
  doc <dir> <page> <status> [--change "<text>"]
  summary <dir> "<text>"`;

export class UsageError extends Error {}
export class MissionError extends Error {}

// Split argv into positionals and flags. Repeatable flags collect into arrays.
const FLAGS = { "--rec": "one", "--option": "many", "--branch": "one", "--note": "one", "--notes": "one", "--evidence": "many", "--change": "one" };
function parseArgs(args, allowed) {
  const pos = [];
  const flags = {};
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (!a.startsWith("--")) { pos.push(a); continue; }
    if (!allowed.includes(a)) throw new UsageError(`unknown flag ${a}`);
    if (i + 1 >= args.length) throw new UsageError(`${a} needs a value`);
    const v = args[++i];
    if (FLAGS[a] === "many") (flags[a] ??= []).push(v);
    else flags[a] = v;
  }
  return { pos, flags };
}

function want(pos, n, cmd) {
  if (pos.length !== n) throw new UsageError(`${cmd}: expected ${n} argument${n === 1 ? "" : "s"} after <dir>, got ${pos.length}`);
}

const allTasks = (m) => (m.plan?.waves ?? []).flatMap((w) => w.tasks ?? []);

// Apply one command to a mission object in place. `now` is an ISO string.
export function applyCommand(mission, cmd, args, now) {
  switch (cmd) {
    case "log": {
      const { pos } = parseArgs(args, []);
      want(pos, 1, cmd);
      (mission.log ??= []).unshift({ at: now, text: pos[0] });
      break;
    }
    case "stage": {
      const { pos } = parseArgs(args, []);
      want(pos, 1, cmd);
      mission.stage = pos[0];
      break;
    }
    case "gate": {
      const { pos } = parseArgs(args, []);
      want(pos, 2, cmd);
      if (!["brief", "plan", "ship"].includes(pos[0])) throw new UsageError(`gate: unknown gate "${pos[0]}" (brief, plan or ship)`);
      (mission.gates ??= {})[pos[0]] = pos[1];
      break;
    }
    case "ask": {
      const { pos, flags } = parseArgs(args, ["--rec", "--option"]);
      want(pos, 1, cmd);
      const item = { question: pos[0] };
      if (flags["--option"]) item.options = flags["--option"];
      if (flags["--rec"] !== undefined) item.recommendation = flags["--rec"];
      (mission.needs_owner ??= []).push(item);
      break;
    }
    case "clear-ask": {
      const { pos } = parseArgs(args, []);
      want(pos, 0, cmd);
      mission.needs_owner = [];
      break;
    }
    case "task": {
      const { pos, flags } = parseArgs(args, ["--branch", "--note"]);
      want(pos, 2, cmd);
      const t = allTasks(mission).find((x) => x.id === pos[0]);
      if (!t) throw new MissionError(`task ${pos[0]} not found in plan.waves`);
      t.status = pos[1];
      if (flags["--branch"] !== undefined) t.branch = flags["--branch"];
      if (flags["--note"] !== undefined) t.note = flags["--note"];
      break;
    }
    case "scenario": {
      const { pos, flags } = parseArgs(args, ["--notes", "--evidence"]);
      want(pos, 2, cmd);
      const s = (mission.tests?.scenarios ?? []).find((x) => x.id === pos[0]);
      if (!s) throw new MissionError(`scenario ${pos[0]} not found in tests.scenarios`);
      s.status = pos[1];
      if (flags["--notes"] !== undefined) s.notes = flags["--notes"];
      for (const e of flags["--evidence"] ?? []) {
        const cut = e.indexOf("::");
        const ev = cut === -1 ? { path: e } : { path: e.slice(0, cut), caption: e.slice(cut + 2) };
        s.evidence ??= [];
        const at = s.evidence.findIndex((x) => x.path === ev.path);
        if (at === -1) s.evidence.push(ev);
        else s.evidence[at] = ev;
      }
      break;
    }
    case "doc": {
      const { pos, flags } = parseArgs(args, ["--change"]);
      want(pos, 2, cmd);
      mission.docs ??= [];
      let d = mission.docs.find((x) => x.page === pos[0]);
      if (!d) {
        if (flags["--change"] === undefined) throw new UsageError(`doc: ${pos[0]} is new, so it needs --change "<what changes>"`);
        d = { page: pos[0], change: flags["--change"], status: pos[1] };
        mission.docs.push(d);
      }
      d.status = pos[1];
      if (flags["--change"] !== undefined) d.change = flags["--change"];
      break;
    }
    case "summary": {
      const { pos } = parseArgs(args, []);
      want(pos, 1, cmd);
      mission.summary = pos[0];
      break;
    }
    default:
      throw new UsageError(`unknown command "${cmd}"`);
  }
  mission.updated = now;
  return mission;
}

// UTC, second precision: 2026-11-19T20:01:02Z.
export const utcNow = () => new Date().toISOString().replace(/\.\d{3}Z$/, "Z");

// Run argv (without node and script). Returns { code, out: [], err: [] }; never exits.
export function run(argv, now = utcNow()) {
  const out = [];
  const err = [];
  const [cmd, dir, ...rest] = argv;
  if (!cmd || !dir || cmd === "-h" || cmd === "--help") return { code: 2, out, err: [USAGE] };
  const jsonPath = join(resolve(dir), "mission.json");
  if (!existsSync(jsonPath)) return { code: 2, out, err: [`error: ${jsonPath} not found`] };
  let mission;
  try {
    mission = JSON.parse(readFileSync(jsonPath, "utf8"));
  } catch (e) {
    return { code: 1, out, err: [`error: mission.json is not valid JSON: ${e.message}`] };
  }
  try {
    applyCommand(mission, cmd, rest, now);
  } catch (e) {
    if (e instanceof UsageError) return { code: 2, out, err: [`error: ${e.message}`, USAGE] };
    if (e instanceof MissionError) return { code: 1, out, err: [`error: ${e.message}`] };
    throw e;
  }
  const { errors } = validateMission(mission);
  if (errors.length) {
    return { code: 1, out, err: ["mission.json not changed; the result would have these problems:", ...errors.map((e) => `  - ${e}`)] };
  }
  writeFileSync(jsonPath, JSON.stringify(mission, null, 2) + "\n");
  const r = renderMission(dir);
  for (const w of r.warnings) err.push(`warn: ${w}`);
  if (!r.ok) return { code: 1, out, err: [...err, ...r.errors.map((e) => `error: ${e}`)] };
  out.push(`${cmd}: ok · ${r.out} (${(r.size / 1024).toFixed(1)} KB)`);
  return { code: 0, out, err };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const r = run(process.argv.slice(2));
  for (const l of r.out) console.log(l);
  for (const l of r.err) console.error(l);
  process.exit(r.code);
}
