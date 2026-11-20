#!/usr/bin/env node
// Render <mission-dir>/mission.json into <mission-dir>/mission.html (zero dependencies).
// Usage: node scripts/loop/render_mission.mjs <mission-dir>
// Exports validateMission and renderMission for scripts/loop/mission.mjs.
import { readFileSync, writeFileSync, existsSync, statSync } from "node:fs";
import { dirname, extname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const MAX_BYTES = 12 * 1024 * 1024;
const MIME = { ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif" };

// ---- validation (essentials of mission.schema.json) ----
let errors = [];
const err = (path, msg) => errors.push(`${path || "(root)"}: ${msg}`);
const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);

function checkObject(v, path, { required = [], allowed, props = {} }) {
  if (!isObj(v)) return err(path, "must be an object"), false;
  for (const k of required) if (!(k in v)) err(path, `missing required key "${k}"`);
  for (const k of Object.keys(v)) {
    if (!allowed.includes(k)) err(path, `unknown key "${k}"`);
    else if (props[k]) props[k](v[k], `${path}.${k}`);
  }
  return true;
}
const str = (v, p) => { if (typeof v !== "string") err(p, "must be a string"); };
const bool = (v, p) => { if (typeof v !== "boolean") err(p, "must be a boolean"); };
const int = (v, p, min) => { if (!Number.isInteger(v) || (min !== undefined && v < min)) err(p, `must be an integer${min !== undefined ? ` >= ${min}` : ""}`); };
const oneOf = (vals) => (v, p) => { if (!vals.includes(v)) err(p, `must be one of ${vals.join(", ")} (got ${JSON.stringify(v)})`); };
const pattern = (re) => (v, p) => { if (typeof v !== "string" || !re.test(v)) err(p, `must match ${re} (got ${JSON.stringify(v)})`); };
const dateTime = (v, p) => { if (typeof v !== "string" || Number.isNaN(Date.parse(v))) err(p, "must be an ISO date-time string"); };
const arrayOf = (item) => (v, p) => { if (!Array.isArray(v)) return err(p, "must be an array"); v.forEach((x, i) => item(x, `${p}[${i}]`)); };
const obj = (spec) => (v, p) => checkObject(v, p, spec);
const gate = oneOf(["pending", "approved"]);

const task = obj({
  required: ["id", "title", "model", "runner", "status"],
  allowed: ["id", "title", "model", "runner", "lead", "depends", "owns", "done_when", "status", "branch", "note", "local_because"],
  props: {
    id: pattern(/^T[0-9]+$/), title: str, model: oneOf(["opus", "sonnet", "haiku"]),
    runner: pattern(/^(cloud|local|lead:[a-z0-9-]+)$/), lead: str, depends: arrayOf(str), owns: arrayOf(str),
    done_when: str, status: oneOf(["pending", "running", "blocked", "done", "fail", "skip"]), branch: str, note: str, local_because: str,
  },
});

const missionSpec = {
  required: ["issue", "title", "stage", "updated", "summary"],
  allowed: ["issue", "title", "size", "stage", "updated", "summary", "gates", "needs_owner", "brief", "plan", "tests", "docs", "log"],
  props: {
    issue: (v, p) => int(v, p), title: str, size: oneOf(["S", "M", "L"]),
    stage: oneOf(["shape", "plan", "build", "verify", "ship", "shipped"]), updated: dateTime, summary: str,
    gates: obj({ allowed: ["brief", "plan", "ship"], props: { brief: gate, plan: gate, ship: gate } }),
    needs_owner: arrayOf(obj({ required: ["question"], allowed: ["question", "options", "recommendation"], props: { question: str, options: arrayOf(str), recommendation: str } })),
    brief: obj({
      allowed: ["problem", "approaches", "mockups", "research", "acceptance", "out_of_scope"],
      props: {
        problem: str,
        approaches: arrayOf(obj({ required: ["name", "summary"], allowed: ["name", "summary", "pros", "cons", "chosen"], props: { name: str, summary: str, pros: arrayOf(str), cons: arrayOf(str), chosen: bool } })),
        mockups: arrayOf(obj({ required: ["label", "url"], allowed: ["label", "url"], props: { label: str, url: str } })),
        research: arrayOf(obj({ required: ["product", "idea", "verdict"], allowed: ["product", "idea", "verdict", "url"], props: { product: str, idea: str, verdict: oneOf(["steal", "avoid", "note"]), url: str } })),
        acceptance: arrayOf(obj({ required: ["id", "when", "then"], allowed: ["id", "when", "then"], props: { id: pattern(/^AC[0-9]+$/), when: str, then: str } })),
        out_of_scope: arrayOf(str),
      },
    }),
    plan: obj({ allowed: ["waves"], props: { waves: arrayOf(obj({ required: ["n", "tasks"], allowed: ["n", "label", "tasks"], props: { n: (v, p) => int(v, p, 0), label: str, tasks: arrayOf(task) } })) } }),
    tests: obj({
      allowed: ["scenarios"],
      props: {
        scenarios: arrayOf(obj({
          required: ["id", "title", "layer", "status"],
          allowed: ["id", "title", "ac", "layer", "status", "notes", "evidence"],
          props: {
            id: pattern(/^S[0-9]+$/), title: str, ac: arrayOf(str), layer: oneOf(["unit", "script", "explore"]),
            status: oneOf(["pending", "running", "pass", "fail", "skip"]), notes: str,
            evidence: arrayOf(obj({ required: ["path"], allowed: ["path", "caption"], props: { path: str, caption: str } })),
          },
        })),
      },
    }),
    docs: arrayOf(obj({ required: ["page", "change", "status"], allowed: ["page", "change", "status"], props: { page: str, change: str, status: oneOf(["pending", "done", "skip"]) } })),
    log: arrayOf(obj({ required: ["at", "text"], allowed: ["at", "text"], props: { at: dateTime, text: str } })),
  },
};

// Returns { errors, warnings }: errors break the schema, warnings don't.
export function validateMission(mission) {
  errors = [];
  const warnings = [];
  checkObject(mission, "", missionSpec);
  if (errors.length === 0) {
    const acIds = new Set((mission.brief?.acceptance ?? []).map((a) => a.id));
    for (const s of mission.tests?.scenarios ?? []) {
      for (const id of s.ac ?? []) if (!acIds.has(id)) warnings.push(`scenario ${s.id} references unknown criterion ${id}`);
    }
  }
  return { errors, warnings };
}

// Validate <dir>/mission.json and write <dir>/mission.html.
// Returns { ok, errors, warnings, out, size }; never exits.
export function renderMission(dir) {
  const missionDir = resolve(dir);
  const jsonPath = join(missionDir, "mission.json");
  if (!existsSync(jsonPath)) return { ok: false, errors: [`${jsonPath} not found`], warnings: [] };
  let mission;
  try {
    mission = JSON.parse(readFileSync(jsonPath, "utf8"));
  } catch (e) {
    return { ok: false, errors: [`mission.json is not valid JSON: ${e.message}`], warnings: [] };
  }
  const { errors: problems, warnings } = validateMission(mission);
  if (problems.length) return { ok: false, errors: problems, warnings };

  // ---- inline evidence ----
  for (const s of mission.tests?.scenarios ?? []) {
    for (const ev of s.evidence ?? []) {
      const mime = MIME[extname(ev.path).toLowerCase()];
      if (!mime) { warnings.push(`${s.id}: evidence "${ev.path}" is not an image type, skipped`); continue; }
      const file = resolve(missionDir, ev.path);
      if (!existsSync(file)) { warnings.push(`${s.id}: evidence file not found: ${file}`); continue; }
      ev.path = `data:${mime};base64,${readFileSync(file).toString("base64")}`;
    }
  }

  // ---- inject ----
  const template = readFileSync(join(here, "mission-template.html"), "utf8");
  const marker = "/*MISSION_JSON*/";
  if (!template.includes(marker)) return { ok: false, errors: [`template is missing ${marker}`], warnings };
  const BS = String.fromCharCode(92);
  const json = JSON.stringify(mission)
    .replaceAll("</", "<" + BS + "/")
    .replaceAll(String.fromCharCode(0x2028), BS + "u2028")
    .replaceAll(String.fromCharCode(0x2029), BS + "u2029");
  // The artifact gallery names the page from <title>, so give each mission its own.
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const html = template
    .replace("<title>Jarvis Mission</title>", () => `<title>${esc(mission.title)} mission</title>`)
    .replace(marker, () => json);

  const out = join(missionDir, "mission.html");
  writeFileSync(out, html);
  const size = statSync(out).size;
  if (size > MAX_BYTES) warnings.push(`output is ${(size / 1048576).toFixed(1)} MB, over the 12 MB budget; shrink evidence images`);
  return { ok: true, errors: [], warnings, out, size };
}

function main() {
  const dir = process.argv[2];
  if (!dir) {
    console.error("usage: node scripts/loop/render_mission.mjs <mission-dir>");
    process.exit(1);
  }
  const r = renderMission(dir);
  for (const w of r.warnings) console.warn(`warn: ${w}`);
  if (!r.ok) {
    console.error(`mission.json has ${r.errors.length} problem${r.errors.length === 1 ? "" : "s"}:`);
    for (const e of r.errors) console.error(`  - ${e}`);
    process.exit(1);
  }
  console.log(`${r.out} (${(r.size / 1024).toFixed(1)} KB)`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) main();
