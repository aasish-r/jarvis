// PreToolUse hook for Bash / PowerShell: blocks destructive git commands and
// unapproved release tags. Fails open on any error. See check() for the rules.
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

const P = "guard-bash: ";

const REASONS = {
  mainPush:
    P +
    "blocked a force push to, or deletion of, main (or a push that would rewrite it). " +
    "Rewriting main destroys other agents' commits and main feeds deploys. " +
    "Safe alternative: push your own branch with `git push origin HEAD:<your-branch>`; " +
    "to update main, rebase on origin/main and push without force.",
  tag:
    P +
    "blocked creating or pushing a release tag (v*). A pushed `v*` tag deploys production. " +
    "Only the ship skill, after the owner says ship, may tag a release. " +
    "Safe alternative: do not tag; push your branch and let the owner ship.",
  resetHard:
    P +
    "blocked `git reset --hard`: it irrecoverably discards uncommitted work, possibly another agent's. " +
    "Safe alternative: `git stash push -m <tag>` first, or `git reset --keep`, " +
    "or `git restore <file>` for a single file.",
  clean:
    P +
    "blocked forced `git clean`: it irrecoverably deletes untracked files, possibly another agent's work. " +
    "Safe alternative: `git clean -n` to preview, then delete the specific paths you mean.",
  branchDelete:
    P +
    "blocked forced branch deletion (`git branch -D` / `-d -f`): it drops unmerged commits. " +
    "Safe alternative: `git branch -d <name>`, which refuses to delete unmerged work.",
  wholeTree:
    P +
    "blocked discarding the working tree (`git checkout .` / `-f`, `git restore .`, `git switch --discard-changes`): " +
    "it irrecoverably throws away all uncommitted changes. " +
    "Safe alternative: restore specific files (`git restore <file>`), or `git stash push -m <tag>` first.",
  stash:
    P +
    "blocked this `git stash` form: the stash stack is shared across worktrees, so bare/indexed " +
    "operations (`stash`, `pop`, `drop`, `clear`, `stash@{n}`) may touch another agent's stash. " +
    "Safe alternative: `git stash push -m <tag>`, then `git stash list` to find its sha " +
    "(`git rev-parse stash@{n}`) and `git stash apply <sha>`.",
  rm: (t) =>
    P +
    `blocked recursive forced \`rm\` of a dangerous target (${t}): it would wipe the filesystem root, ` +
    "home, the repo root, one of their ancestors, or .git. " +
    "Safe alternative: delete the specific subdirectory you mean, e.g. `rm -rf ./dist`.",
};

// ---------------------------------------------------------------------------
// Shell parsing

function stripHeredocs(cmd) {
  const lines = cmd.split("\n");
  const out = [];
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    out.push(line);
    const m = /<<-?\s*(['"]?)([A-Za-z_][\w-]*)\1/.exec(line);
    if (!m || line[m.index + 2] === "<") continue;
    // Piped to a shell, xargs or eval: the body is executed, so scan it.
    if (/\|\s*(ba|z|da|k)?sh\b|\bxargs\b|\beval\b/i.test(line)) continue;
    if (
      /(^|[\s;&|(])((ba|z|da|k)?sh|pwsh|powershell)(\.exe)?\s/i.test(
        line.slice(0, m.index),
      )
    )
      continue;
    let j = i + 1;
    while (j < lines.length && lines[j].trim() !== m[2]) j++;
    // Unterminated (e.g. `<<` inside a quoted string): strip nothing, so the
    // following lines are still checked.
    if (j < lines.length) {
      out.push(lines[j]);
      i = j;
    }
  }
  return out.join("\n");
}

export function splitSegments(cmd) {
  const segs = [];
  let cur = "";
  let q = null;
  const n = cmd.length;
  const push = () => {
    segs.push(cur);
    cur = "";
  };
  for (let i = 0; i < n; i++) {
    const c = cmd[i];
    if (q) {
      cur += c;
      if (q === '"' && c === "\\" && i + 1 < n) {
        cur += cmd[++i];
        continue;
      }
      if (c === q) q = null;
      continue;
    }
    if (c === "'" || c === '"') {
      q = c;
      cur += c;
      continue;
    }
    if (c === "\\") {
      if (cmd[i + 1] === "\n") {
        i++;
        cur += " ";
      } else if (cmd[i + 1] === "\r" && cmd[i + 2] === "\n") {
        i += 2;
        cur += " ";
      } else {
        cur += c;
        if (i + 1 < n) cur += cmd[++i];
      }
      continue;
    }
    if (c === "\n" || c === "\r" || c === ";") {
      push();
      continue;
    }
    if (c === "|") {
      if (cmd[i + 1] === "|" || cmd[i + 1] === "&") i++;
      push();
      continue;
    }
    if (c === "&") {
      if (cmd[i + 1] === "&") {
        i++;
        push();
        continue;
      }
      if (cmd[i - 1] === ">" || cmd[i - 1] === "<" || cmd[i + 1] === ">") {
        cur += c;
        continue;
      }
      push();
      continue;
    }
    cur += c;
  }
  push();
  return segs;
}

export function tokenize(seg) {
  const tokens = [];
  let cur = "";
  let has = false;
  let q = null;
  const flush = () => {
    if (cur || has) tokens.push(cur);
    cur = "";
    has = false;
  };
  for (let i = 0; i < seg.length; i++) {
    const c = seg[i];
    if (q === "'") {
      if (c === "'") q = null;
      else cur += c;
      continue;
    }
    if (q === '"') {
      if (c === '"') q = null;
      else if (c === "\\" && i + 1 < seg.length && '"\\$`'.includes(seg[i + 1]))
        cur += seg[++i];
      else cur += c;
      continue;
    }
    if (c === "'" || c === '"') {
      q = c;
      has = true;
      continue;
    }
    if (c === "\\") {
      const nx = seg[i + 1];
      if (nx !== undefined && /[\s'"$;&|()<>`*?[\]{}!#~\\]/.test(nx)) {
        cur += nx;
        i++;
      } else {
        cur += c; // keep literal (Windows paths such as C:\x)
      }
      continue;
    }
    if (/\s/.test(c)) flush();
    else cur += c;
  }
  flush();
  return tokens;
}

// Contents of $(...) and `...` outside single quotes (best effort).
export function substitutions(s) {
  const out = [];
  let q = null;
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (q === "'") {
      if (c === "'") q = null;
      continue;
    }
    if (c === "\\") {
      i++;
      continue;
    }
    if (c === "'") {
      q = "'";
      continue;
    }
    if (c === '"') {
      q = q === '"' ? null : '"';
      continue;
    }
    if (c === "$" && s[i + 1] === "(") {
      let depth = 1;
      let j = i + 2;
      for (; j < s.length && depth > 0; j++) {
        if (s[j] === "(") depth++;
        else if (s[j] === ")") depth--;
      }
      out.push(s.slice(i + 2, depth === 0 ? j - 1 : j));
      i += 1; // continue scanning inside too: nested ones are re-found on recursion
      continue;
    }
    if (c === "`") {
      let j = i + 1;
      while (j < s.length && s[j] !== "`") {
        if (s[j] === "\\") j++;
        j++;
      }
      out.push(s.slice(i + 1, j));
      i = j;
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// Path helpers (Windows `C:\x`, `C:/x`, Git Bash `/c/x`, posix)

function canon(p, cwd) {
  p = String(p).replace(/\\/g, "/");
  const m = /^\/([A-Za-z])(\/.*)?$/.exec(p) || /^([A-Za-z]):(\/.*)?$/.exec(p);
  let drive = "";
  let rest;
  if (m) {
    drive = m[1].toUpperCase();
    rest = m[2] || "/";
  } else if (p.startsWith("/")) {
    rest = p;
  } else {
    if (!cwd) return null;
    const b = canon(cwd, null);
    if (!b) return null;
    drive = b.drive;
    rest = b.rest + "/" + p;
  }
  rest = path.posix.normalize(rest);
  if (rest.length > 1 && rest.endsWith("/")) rest = rest.slice(0, -1);
  const fold = drive || process.platform === "win32";
  return { drive, rest: fold ? rest.toLowerCase() : rest };
}

const sameDrive = (a, b) => a.drive === b.drive;
const eq = (a, b) => !!a && !!b && sameDrive(a, b) && a.rest === b.rest;
// is `a` equal to or an ancestor of `b`?
const isAncestorOrSelf = (a, b) =>
  !!a &&
  !!b &&
  sameDrive(a, b) &&
  (a.rest === "/" || b.rest === a.rest || b.rest.startsWith(a.rest + "/"));

function isDangerousRmTarget(t, ctx) {
  if (!t) return false;
  let base = t;
  if (/^(\/|\\)+$/.test(base)) return true;
  if (base === "*" || base === "**" || base === ".*") return true;
  if (/[\\/]\*+$/.test(base)) {
    base = base.replace(/[\\/]\*+$/, "");
    if (base === "") return true;
  }
  let p = base.replace(/[\\/]+$/, "");
  if (p === "") return true;
  if (/^(\.\/)*\.{1,2}$/.test(p) || /^(\.\.\/)+\.\.?$/.test(p)) return true;
  if (/^(\.\/)*\.git$/.test(p)) return true;
  if (p === "~" || p === "$HOME" || p === "${HOME}") {
    if (!ctx.home) return true;
    p = ctx.home;
  } else if (/^(~|\$HOME|\$\{HOME\})[\\/]/.test(p)) {
    if (ctx.home) p = p.replace(/^(~|\$HOME|\$\{HOME\})/, ctx.home);
  }
  if (/^[A-Za-z]:$/.test(p) || /^\/[A-Za-z]$/.test(p)) return true;
  if (p.includes("$")) return false; // unresolved variable: unknown
  const abs = canon(p, ctx.cwd);
  if (!abs) return false;
  if (abs.rest === "/") return true;
  const home = ctx.home ? canon(ctx.home, null) : null;
  if (isAncestorOrSelf(abs, home)) return true;
  const rootDir = ctx.repoRoot ? canon(ctx.repoRoot, null) : null;
  if (isAncestorOrSelf(abs, rootDir)) return true;
  if (ctx.repoRoot && eq(abs, canon(ctx.repoRoot + "/.git", null))) return true;
  return false;
}

// ---------------------------------------------------------------------------
// Per-command checks

// Git accepts any unique prefix of a long option. Canonicalise `--forc` to
// `--force` etc. (prefixes of at least 4 chars including the dashes).
function canonLong(name, known) {
  if (known.includes(name)) return name;
  if (!name.startsWith("--") || name.length < 4) return name;
  return known.find((k) => k.startsWith(name)) ?? name;
}
const hasLong = (args, opt, known = [opt]) =>
  args.some((a) => {
    if (a === "--") return false;
    return a.startsWith("--") && canonLong(a.split("=")[0], known) === opt;
  });

const isCluster = (a) => /^-[A-Za-z]+$/.test(a);

function checkRm(args, ctx) {
  let rec = false;
  let force = false;
  let end = false;
  const targets = [];
  for (const a of args) {
    if (!end && a === "--") {
      end = true;
    } else if (!end && a.startsWith("--")) {
      const n = canonLong(a.split("=")[0], ["--recursive", "--force"]);
      if (n === "--recursive") rec = true;
      if (n === "--force") force = true;
    } else if (!end && isCluster(a)) {
      if (/[rR]/.test(a)) rec = true;
      if (a.includes("f")) force = true;
    } else {
      targets.push(a);
    }
  }
  if (!(rec && force)) return null;
  for (const t of targets)
    if (isDangerousRmTarget(t, ctx)) return REASONS.rm(t);
  return null;
}

function checkRemoveItem(args, ctx) {
  const rec = args.some((a) => /^-r(e(c(u(r(s(e)?)?)?)?)?)?$/i.test(a));
  const force = args.some((a) => /^-fo(r(c(e)?)?)?$/i.test(a));
  if (!(rec && force)) return null;
  for (const t of args.filter((a) => !a.startsWith("-")))
    if (isDangerousRmTarget(t, ctx)) return REASONS.rm(t);
  return null;
}

const isMain = (name) => name.replace(/^refs\/heads\//, "") === "main";

function isTagish(name) {
  if (!name) return false;
  if (name.startsWith("refs/heads/")) return false;
  if (name.startsWith("refs/tags/")) {
    const r = name.slice("refs/tags/".length);
    return /^v\d/.test(r) || r.includes("*");
  }
  if (name.startsWith("refs/")) return false;
  return /^v\d/.test(name);
}

function checkPush(args, ctx, approved) {
  let force = false;
  let del = false;
  let tags = false;
  let all = false;
  let mirror = false;
  let hasRepo = false;
  let end = false;
  const pos = [];
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (end || !a.startsWith("-") || a === "-") {
      pos.push(a);
      continue;
    }
    if (a === "--") {
      end = true;
      continue;
    }
    if (a.startsWith("--")) {
      const eqi = a.indexOf("=");
      const name = canonLong(eqi < 0 ? a : a.slice(0, eqi), [
        "--force",
        "--force-with-lease",
        "--force-if-includes",
        "--delete",
        "--tags",
        "--follow-tags",
        "--all",
        "--branches",
        "--mirror",
        "--repo",
        "--push-option",
        "--receive-pack",
        "--exec",
      ]);
      if (
        name === "--force" ||
        name === "--force-with-lease" ||
        name === "--force-if-includes"
      )
        force = true;
      else if (name === "--delete") del = true;
      else if (name === "--tags" || name === "--follow-tags") tags = true;
      else if (name === "--all" || name === "--branches") all = true;
      else if (name === "--mirror") mirror = true;
      else if (name === "--repo") {
        hasRepo = true;
        if (eqi < 0) i++;
      } else if (
        (name === "--push-option" ||
          name === "--receive-pack" ||
          name === "--exec") &&
        eqi < 0
      )
        i++;
      continue;
    }
    for (let k = 1; k < a.length; k++) {
      const ch = a[k];
      if (ch === "f") force = true;
      else if (ch === "d") del = true;
      else if (ch === "o") {
        if (k === a.length - 1) i++;
        break;
      }
    }
  }
  if (mirror) return REASONS.mainPush;

  let specs = hasRepo ? pos : pos.slice(1);
  if (specs[0] === "tag" && specs.length > 1)
    specs = specs.slice(1).map((s) => "refs/tags/" + s);

  let mainHit = false;
  let tagHit = tags;
  let explicit = 0;
  let anyPlus = false;
  for (const s of specs) {
    const plus = s.startsWith("+");
    if (plus) anyPlus = true;
    const body = plus ? s.slice(1) : s;
    const ci = body.indexOf(":");
    let src = body;
    let dst = body;
    if (ci >= 0) {
      src = body.slice(0, ci);
      dst = body.slice(ci + 1) || src;
    }
    const deleting = del || (ci >= 0 && src === "");
    if (ci < 0 && (src === "HEAD" || src === "@") && !deleting) continue; // implicit current branch
    explicit++;
    if (deleting) {
      if (isMain(dst)) mainHit = true;
      if (isTagish(dst)) tagHit = true;
      continue;
    }
    if (
      (force || plus) &&
      (isMain(dst) || (dst.includes("*") && !dst.startsWith("refs/tags/")))
    )
      mainHit = true;
    if (isTagish(src) || isTagish(dst)) tagHit = true;
  }
  if ((force || anyPlus) && all) mainHit = true;
  if ((force || anyPlus) && explicit === 0 && !all && ctx.headBranch === "main")
    mainHit = true;

  if (mainHit) return REASONS.mainPush;
  if (tagHit && !approved) return REASONS.tag;
  return null;
}

function checkTag(args, approved) {
  if (approved) return null;
  const longVal = new Set([
    "--message",
    "--file",
    "--local-user",
    "--sort",
    "--contains",
    "--no-contains",
    "--merged",
    "--no-merged",
    "--points-at",
    "--format",
    "--cleanup",
  ]);
  const listFlags = new Set([
    "--list",
    "--contains",
    "--no-contains",
    "--merged",
    "--no-merged",
    "--points-at",
  ]);
  let nonCreate = false;
  let end = false;
  const pos = [];
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (end || !a.startsWith("-") || a === "-") {
      pos.push(a);
      continue;
    }
    if (a === "--") {
      end = true;
      continue;
    }
    if (a.startsWith("--")) {
      const eqi = a.indexOf("=");
      const name = eqi < 0 ? a : a.slice(0, eqi);
      if (listFlags.has(name) || name === "--delete" || name === "--verify")
        nonCreate = true;
      if (longVal.has(name) && eqi < 0) i++;
      continue;
    }
    for (let k = 1; k < a.length; k++) {
      const ch = a[k];
      if (ch === "l" || ch === "n" || ch === "d" || ch === "v")
        nonCreate = true;
      else if (ch === "m" || ch === "F" || ch === "u") {
        if (k === a.length - 1) i++;
        break;
      }
    }
  }
  if (nonCreate) return null;
  if (pos[0] && /^v\d/.test(pos[0].replace(/^refs\/tags\//, ""))) return REASONS.tag;
  return null;
}

function checkClean(args) {
  const force = args.some(
    (a) => canonLong(a.split("=")[0], ["--force"]) === "--force" || (isCluster(a) && a.includes("f")),
  );
  const dry = args.some(
    (a) =>
      canonLong(a.split("=")[0], ["--dry-run"]) === "--dry-run" ||
      (isCluster(a) && a.includes("n")),
  );
  return force && !dry ? REASONS.clean : null;
}

function checkBranch(args) {
  let big = false;
  let del = false;
  let force = false;
  for (const a of args) {
    if (a === "--") break;
    if (a.startsWith("--")) {
      const name = canonLong(a.split("=")[0], ["--delete", "--force"]);
      if (name === "--delete") del = true;
      if (name === "--force") force = true;
    } else if (isCluster(a)) {
      if (a.includes("D")) big = true;
      if (a.includes("d")) del = true;
      if (a.includes("f")) force = true;
    }
  }
  return big || (del && force) ? REASONS.branchDelete : null;
}

function wholeTree(a) {
  return (
    /^(?:\.\/*)+$/.test(a) ||
    /^(?:\.\/*)*\*+$/.test(a) ||
    /^:\/[./*]*$/.test(a) ||
    /^:\(top\)[./*]*$/.test(a)
  );
}

function checkCheckout(args) {
  const forced = args.some(
    (a) =>
      a !== "--" &&
      (canonLong(a.split("=")[0], ["--force"]) === "--force" ||
        (isCluster(a) && a.includes("f"))),
  );
  if (forced) return REASONS.wholeTree;
  return args.some((a) => a !== "--" && !a.startsWith("-") && wholeTree(a))
    ? REASONS.wholeTree
    : null;
}

function checkSwitch(args) {
  return hasLong(args, "--discard-changes") ||
    hasLong(args, "--force") ||
    args.some((a) => isCluster(a) && a.includes("f"))
    ? REASONS.wholeTree
    : null;
}

function checkRestore(args) {
  let staged = false;
  let worktree = false;
  for (const a of args) {
    if (a === "--staged") staged = true;
    else if (a === "--worktree") worktree = true;
    else if (isCluster(a)) {
      if (a.includes("S")) staged = true;
      if (a.includes("W")) worktree = true;
    }
  }
  if (staged && !worktree) return null;
  return args.some((a) => a !== "--" && !a.startsWith("-") && wholeTree(a))
    ? REASONS.wholeTree
    : null;
}

function checkStash(args) {
  const hasMsg = (xs) =>
    xs.some(
      (a) =>
        a === "--message" ||
        a.startsWith("--message=") ||
        (!a.startsWith("--") && /^-[A-Za-z]*m/.test(a)),
    );
  if (args.length === 0) return REASONS.stash;
  const first = args[0];
  if (first.startsWith("-")) return hasMsg(args) ? null : REASONS.stash;
  switch (first) {
    case "push":
      return hasMsg(args.slice(1)) ? null : REASONS.stash;
    case "save":
    case "pop":
    case "drop":
    case "clear":
      return REASONS.stash;
    case "apply": {
      const pos = args.slice(1).filter((a) => !a.startsWith("-"));
      if (pos.length === 0) return REASONS.stash;
      if (/^stash@\{[^}]*\}$/.test(pos[0]) || /^\d{1,6}$/.test(pos[0]))
        return REASONS.stash;
      return null;
    }
    default:
      return null;
  }
}

const GIT_VALUE_OPTS = new Set([
  "-C",
  "-c",
  "--git-dir",
  "--work-tree",
  "--namespace",
  "--super-prefix",
  "--config-env",
]);

function checkGit(args, ctx, approved) {
  let i = 0;
  while (i < args.length && args[i].startsWith("-"))
    i += GIT_VALUE_OPTS.has(args[i]) ? 2 : 1;
  const sub = args[i];
  if (sub === undefined) return null;
  const rest = args.slice(i + 1);
  switch (sub) {
    case "push":
      return checkPush(rest, ctx, approved);
    case "reset":
      return hasLong(rest, "--hard") ? REASONS.resetHard : null;
    case "clean":
      return checkClean(rest);
    case "branch":
      return checkBranch(rest);
    case "checkout":
      return checkCheckout(rest);
    case "restore":
      return checkRestore(rest);
    case "switch":
      return checkSwitch(rest);
    case "stash":
      return checkStash(rest);
    case "tag":
      return checkTag(rest, approved);
    default:
      return null;
  }
}

// ---------------------------------------------------------------------------
// Segment / command drivers

const baseName = (w) =>
  w
    .replace(/\\/g, "/")
    .split("/")
    .pop()
    .toLowerCase()
    .replace(/\.exe$/, "");
const isAssign = (w) => /^[A-Za-z_][A-Za-z0-9_]*=/.test(w);
const KEYWORDS = new Set([
  "if",
  "then",
  "else",
  "elif",
  "do",
  "while",
  "until",
  "!",
]);
const SHELLS = new Set(["bash", "sh", "zsh", "dash", "ksh"]);
const PS = new Set(["powershell", "pwsh"]);

function checkSegment(tokensIn, ctx, approvedIn, depth) {
  const t = tokensIn.slice();
  let opened = false;
  for (;;) {
    if (!t.length) return null;
    const h = t[0];
    if (/^\(+$/.test(h) || h === "{" || KEYWORDS.has(h)) {
      if (h.startsWith("(")) opened = true;
      t.shift();
    } else if (h.startsWith("(")) {
      opened = true;
      t[0] = h.replace(/^\(+/, "");
    } else break;
  }
  while (t.length) {
    const l = t[t.length - 1];
    if (/^[)}]+$/.test(l)) t.pop();
    else {
      if (opened && l.endsWith(")")) t[t.length - 1] = l.replace(/\)+$/, "");
      break;
    }
  }
  if (!t.length) return null;
  const approved = approvedIn || t[0] === "LOOP_SHIP_APPROVED=1";

  let i = 0;
  for (;;) {
    const w = t[i];
    if (w === undefined) return null;
    if (isAssign(w)) {
      i++;
      continue;
    }
    const name = baseName(w);
    if (name === "env") {
      i++;
      while (i < t.length && (t[i].startsWith("-") || isAssign(t[i]))) {
        if (["-u", "-C", "-S"].includes(t[i])) i++;
        i++;
      }
      continue;
    }
    if (
      ["command", "builtin", "time", "nohup", "exec", "setsid"].includes(name)
    ) {
      i++;
      while (i < t.length && t[i].startsWith("-")) i++;
      continue;
    }
    if (name === "nice") {
      i++;
      while (i < t.length && t[i].startsWith("-")) {
        if (t[i] === "-n") i++;
        i++;
      }
      continue;
    }
    if (name === "sudo") {
      i++;
      while (i < t.length && t[i].startsWith("-")) {
        if (["-u", "-g", "-h", "-p", "-C", "-r", "-t", "-U"].includes(t[i]))
          i++;
        i++;
      }
      continue;
    }
    if (name === "timeout") {
      i++;
      while (i < t.length && t[i].startsWith("-")) {
        if (["-s", "-k", "--signal", "--kill-after"].includes(t[i])) i++;
        i++;
      }
      i++;
      continue;
    }
    break;
  }

  const cmd = baseName(t[i]);
  const args = t.slice(i + 1);

  if (SHELLS.has(cmd)) {
    const j = args.findIndex((a) => /^-[A-Za-z]*c[A-Za-z]*$/.test(a));
    if (j >= 0 && args[j + 1] !== undefined)
      return checkCommand(args[j + 1], ctx, approved, depth + 1);
    return null;
  }
  if (PS.has(cmd)) {
    const j = args.findIndex((a) => /^-c(o(m(m(a(n(d)?)?)?)?)?)?$/i.test(a));
    if (j >= 0 && args[j + 1] !== undefined)
      return checkCommand(
        args.slice(j + 1).join(" "),
        ctx,
        approved,
        depth + 1,
      );
    return null;
  }
  if (cmd === "cmd") {
    const j = args.findIndex((a) => /^\/[ck]$/i.test(a));
    if (j >= 0 && args[j + 1] !== undefined)
      return checkCommand(
        args.slice(j + 1).join(" "),
        ctx,
        approved,
        depth + 1,
      );
    return null;
  }
  if (cmd === "eval")
    return args.length
      ? checkCommand(args.join(" "), ctx, approved, depth + 1)
      : null;
  if (cmd === "git") return checkGit(args, ctx, approved);
  if (cmd === "rm") return checkRm(args, ctx);
  if (cmd === "remove-item") return checkRemoveItem(args, ctx);
  return null;
}

function checkCommand(command, ctx, approved, depth) {
  if (depth > 5) return null;
  const cmd = stripHeredocs(command);
  for (const sub of substitutions(cmd)) {
    const r = checkCommand(sub, ctx, false, depth + 1);
    if (r) return r;
  }
  for (const seg of splitSegments(cmd)) {
    const r = checkSegment(tokenize(seg), ctx, approved, depth);
    if (r) return r;
  }
  return null;
}

/**
 * @param {string} command
 * @param {{cwd?: string, headBranch?: string|null, repoRoot?: string|null, home?: string|null}} [ctx]
 * @returns {string|null} deny reason, or null to allow
 */
export function check(command, ctx = {}) {
  try {
    if (typeof command !== "string" || !command) return null;
    return checkCommand(command, ctx || {}, false, 0);
  } catch {
    return null;
  }
}

// ---------------------------------------------------------------------------
// Hook entry point

function git(args, cwd) {
  try {
    const out = execFileSync("git", args, {
      cwd,
      timeout: 2000,
      stdio: ["ignore", "pipe", "ignore"],
    });
    return String(out).trim() || null;
  } catch {
    return null;
  }
}

function makeCtx(cwd) {
  let head;
  let root;
  let haveHead = false;
  let haveRoot = false;
  return {
    cwd,
    get home() {
      try {
        return os.homedir();
      } catch {
        return null;
      }
    },
    get headBranch() {
      if (!haveHead) {
        haveHead = true;
        head = git(["rev-parse", "--abbrev-ref", "HEAD"], cwd);
      }
      return head;
    },
    get repoRoot() {
      if (!haveRoot) {
        haveRoot = true;
        root =
          git(["rev-parse", "--show-toplevel"], cwd) ||
          process.env.CLAUDE_PROJECT_DIR ||
          null;
      }
      return root;
    },
  };
}

function main() {
  try {
    const input = JSON.parse(readFileSync(0, "utf8"));
    if (!input || typeof input !== "object") return;
    if (
      input.tool_name &&
      input.tool_name !== "Bash" &&
      input.tool_name !== "PowerShell"
    )
      return;
    const command = input.tool_input && input.tool_input.command;
    if (typeof command !== "string" || !command) return;
    const cwd =
      typeof input.cwd === "string" && input.cwd ? input.cwd : process.cwd();
    const reason = check(command, makeCtx(cwd));
    if (reason) {
      process.stdout.write(
        JSON.stringify({
          hookSpecificOutput: {
            hookEventName: "PreToolUse",
            permissionDecision: "deny",
            permissionDecisionReason: reason,
          },
        }),
      );
    }
  } catch {
    // fail open
  }
}

try {
  if (
    process.argv[1] &&
    import.meta.url === pathToFileURL(process.argv[1]).href
  )
    main();
} catch {
  // fail open
}
