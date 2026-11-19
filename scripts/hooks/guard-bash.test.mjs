import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { check } from "./guard-bash.mjs";

const scriptPath = fileURLToPath(new URL("./guard-bash.mjs", import.meta.url));

const base = {
  cwd: "/repo/sub",
  repoRoot: "/repo",
  home: "/home/u",
  headBranch: "feature",
};
const ctx = (o = {}) => ({ ...base, ...o });

function deny(cmd, o, match) {
  test(`deny: ${cmd}${o ? ` ${JSON.stringify(o)}` : ""}`, () => {
    const r = check(cmd, ctx(o));
    assert.equal(typeof r, "string", `expected deny for: ${cmd}`);
    assert.ok(r.startsWith("guard-bash: "), r);
    if (match) assert.match(r, match);
  });
}

function allow(cmd, o) {
  test(`allow: ${cmd}${o ? ` ${JSON.stringify(o)}` : ""}`, () => {
    assert.equal(check(cmd, ctx(o)), null, `expected allow for: ${cmd}`);
  });
}

const main = { headBranch: "main" };
const TAG =
  /Only the ship skill, after the owner says ship, may tag a release\./;

// 1. force push to main
for (const c of [
  "git push --force origin main",
  "git push -f origin main",
  "git push -fu origin main",
  "git push --force-with-lease origin main",
  "git push --force-with-lease=main:abc origin main",
  "git push --force-if-includes origin main",
  "git push -f origin HEAD:main",
  "git push -f origin feature:main",
  "git push -f origin refs/heads/main",
  "git push origin +main",
  "git push origin +HEAD:main",
  "git push origin --delete main",
  "git push origin :main",
  "git -C /x push -f origin main",
  "git.exe push -f origin main",
])
  deny(c, undefined, /main/);
deny("git push -f", main);
deny("git push -f origin", main);
deny("git push --force-with-lease", main);
allow("git push -f");
allow("git push -f origin");
allow("git push");
allow("git push origin HEAD:main");
allow("git push -u origin claude/x");
allow("git push --force origin claude/x");
allow("git push --force-with-lease origin feature");
allow("git push -f", main && { headBranch: null });

// 2. reset --hard
deny("git reset --hard", undefined, /git stash push -m/);
deny("git reset --hard HEAD~1");
deny("git reset HEAD~1 --hard");
allow("git reset --soft HEAD~1");
allow("git reset --keep HEAD~1");
allow("git reset HEAD file.txt");

// 3. clean
for (const c of [
  "git clean -f",
  "git clean -fd",
  "git clean -xdf",
  "git clean -dfx",
  "git clean --force -d",
])
  deny(c, undefined, /git clean -n/);
allow("git clean -n");
allow("git clean -nfd");
allow("git clean -fd --dry-run");
allow("git clean -d");

// 4. branch deletion
for (const c of [
  "git branch -D x",
  "git branch -Dr x",
  "git branch --delete --force x",
  "git branch -d -f x",
  "git branch -df x",
])
  deny(c, undefined, /git branch -d <name>/);
allow("git branch -d x");
allow("git branch");
allow("git branch -a");

// 5. whole-tree discard
for (const c of [
  "git checkout .",
  "git checkout -- .",
  "git checkout HEAD -- .",
  "git restore .",
  "git restore --worktree .",
  "git restore -s HEAD .",
  "git restore --staged --worktree .",
  "git checkout ./",
  "git checkout :/",
  "git restore *",
  "git restore -- :(top)",
  "git checkout -- ./",
])
  deny(c);
allow("git restore --staged .");
allow("git checkout -- src/a.ts");
allow("git restore src/a.ts");
allow("git checkout main");
allow("git checkout -b x");

// 6. stash
for (const c of [
  "git stash",
  "git stash -u",
  "git stash push",
  "git stash push -u",
  "git stash save x",
  "git stash pop",
  "git stash pop stash@{1}",
  "git stash drop",
  "git stash clear",
  "git stash apply",
  "git stash apply stash@{0}",
  "git stash apply 1",
])
  deny(c, undefined, /git stash push -m <tag>/);
allow("git stash push -m foo");
allow("git stash push -u -m x");
allow("git stash push --message=x");
allow("git stash push -mfoo");
allow("git stash -u -m x");
allow("git stash apply abc1234");
allow("git stash apply 0123456789abcdef0123456789abcdef01234567");
allow("git stash list");
allow("git stash show -p stash@{0}");
allow("git stash branch newb abc1234");

// 7. rm -rf
for (const c of [
  "rm -rf /",
  "rm -rf /*",
  "rm -rf ~",
  "rm -rf ~/",
  "rm -rf $HOME",
  'rm -rf "${HOME}"',
  "rm -rf .",
  "rm -rf ./",
  "rm -rf ..",
  "rm -rf ../",
  "rm -rf *",
  "rm -rf .git",
  "rm -rf /repo/.git",
  "rm -rf /repo",
  "rm -rf ../..",
  "rm -rf /home/u",
  "rm -fr /",
  "rm -Rf /",
  "rm -r -f /",
  "rm --recursive --force /",
  "rm -rfv /",
  "rm -rf C:\\",
  "rm -rf C:/",
  "rm -rf /c/",
  "sudo rm -rf /",
  "rm -rf -- /",
])
  deny(c, undefined, /rm -rf \.\/dist/);
deny("rm -rf .git", { cwd: "/repo" });
deny("rm -rf ../x/../..", { cwd: "/repo/sub/deeper" });
allow("rm -r /");
allow("rm -rf node_modules");
allow("rm -rf build/");
allow("rm -rf /tmp/foo");
allow("rm -rf ./dist");
allow("rm -rf ../sibling");
allow("rm -f somefile");

// 8. release tags
for (const c of [
  "git tag v1.2.3",
  'git tag -a v1.2.3 -m "x"',
  "git tag -f v1",
  "git tag -s v2 HEAD",
  'git tag -a -m "very nice" v1',
  "git tag v2foo",
  "git push origin v1.2.3",
  "git push origin refs/tags/v1.2.3",
  "git push origin HEAD:refs/tags/v1",
  "git push origin +v1",
  "git push origin tag v1.2.3",
  "git push --tags",
  "git push origin --follow-tags",
  "git push origin :refs/tags/v1",
  "git push origin --delete v1",
  "git push origin v2-branch",
])
  deny(c, undefined, TAG);
deny("git tag v1", undefined, /deploys production/);
allow("git tag");
allow("git tag -l");
allow('git tag --list "v*"');
allow("git tag -n");
allow("git tag --sort=-creatordate");
allow("git tag -l -n --sort -creatordate");
allow("git tag --contains abc1234");
allow("git tag -d v1");
allow("git tag --points-at HEAD");
allow("git push origin refs/heads/v1-branch");
allow("git tag build-1");
allow("LOOP_SHIP_APPROVED=1 git tag v1.2.4");
allow("LOOP_SHIP_APPROVED=1 git push origin v1.2.4");
deny("LOOP_SHIP_APPROVED=1 true && git tag v1", undefined, TAG);
deny("export LOOP_SHIP_APPROVED=1; git tag v1", undefined, TAG);
deny("LOOP_SHIP_APPROVED=1 git push -f origin main", undefined, /main/);
deny("FOO=1 LOOP_SHIP_APPROVED=1 git tag v1", undefined, TAG);

// compound commands, wrappers, nested shells
deny("cd x && git reset --hard");
deny("echo hi; git clean -fd");
deny("ls | git stash");
deny("echo a\ngit reset --hard");
deny("echo a\r\ngit reset --hard");
deny('bash -c "git reset --hard"');
deny("sh -c 'cd x && git clean -fd'");
deny('powershell -Command "git reset --hard"');
deny('pwsh -c "git reset --hard"');
deny("echo $(git reset --hard)");
deny("echo `git reset --hard`");
deny("(git reset --hard)");
deny("{ git reset --hard; }");
deny("false || git reset --hard");
deny("sudo git reset --hard");
deny("env FOO=1 git reset --hard");
deny("FOO=1 git reset --hard");
deny("timeout 5 git reset --hard");
deny("git -C /x -c a=b --no-pager reset --hard");
deny("/usr/bin/git reset --hard");
deny("true &\ngit reset --hard");
deny("git status && git push -f origin main", undefined, /main/);
allow('LOOP_SHIP_APPROVED=1 bash -c "git tag v1"');

// quoted mentions are not commands
allow('git commit -m "don\'t git reset --hard"');
allow("echo 'rm -rf /'");
allow('echo "git push -f origin main; git clean -fd"');
allow("git commit -m \"$(cat <<'EOF'\ngit reset --hard is blocked\nEOF\n)\"");
// an unterminated "<<" (here inside a string) must not hide later lines
deny('echo "a <<EOF"\ngit reset --hard');
allow('grep "git tag v1" notes.txt');
allow("ls -la");
allow("npm test 2>&1 | tail -5");
allow("git status");
allow("");

test("headBranch is only read when needed", () => {
  let reads = 0;
  const lazy = {
    cwd: "/repo",
    repoRoot: "/repo",
    home: "/home/u",
    get headBranch() {
      reads++;
      return "feature";
    },
  };
  for (const c of [
    "git push",
    "git push -f origin feature",
    "git status",
    "rm -rf dist",
    "ls",
  ])
    assert.equal(check(c, lazy), null);
  assert.equal(reads, 0);
  assert.equal(check("git push -f", lazy), null);
  assert.equal(reads, 1);
});

test("check never throws on odd input", () => {
  assert.equal(check(undefined), null);
  assert.equal(check('git "unterminated'), null);
  assert.equal(check("git push", {}), null);
  assert.equal(check("rm -rf foo", {}), null);
});

// end-to-end
function run(input) {
  return spawnSync(process.execPath, [scriptPath], { input, encoding: "utf8" });
}

test("e2e: git reset --hard is denied with the hook JSON shape", () => {
  const r = run(
    JSON.stringify({
      tool_name: "Bash",
      tool_input: { command: "git reset --hard" },
      cwd: process.cwd(),
    }),
  );
  assert.equal(r.status, 0);
  const out = JSON.parse(r.stdout);
  assert.equal(out.hookSpecificOutput.hookEventName, "PreToolUse");
  assert.equal(out.hookSpecificOutput.permissionDecision, "deny");
  assert.match(
    out.hookSpecificOutput.permissionDecisionReason,
    /^guard-bash: /,
  );
});

test("e2e: benign command is allowed silently", () => {
  const r = run(
    JSON.stringify({ tool_name: "Bash", tool_input: { command: "ls -la" } }),
  );
  assert.equal(r.status, 0);
  assert.equal(r.stdout, "");
});

test("e2e: garbage stdin fails open", () => {
  const r = run("not json");
  assert.equal(r.status, 0);
  assert.equal(r.stdout, "");
});

test("e2e: PowerShell tool is guarded too", () => {
  const r = run(
    JSON.stringify({
      tool_name: "PowerShell",
      tool_input: { command: "git clean -fd" },
    }),
  );
  assert.equal(r.status, 0);
  assert.equal(
    JSON.parse(r.stdout).hookSpecificOutput.permissionDecision,
    "deny",
  );
});

test("e2e: missing tool_input fails open", () => {
  const r = run(JSON.stringify({ tool_name: "Bash" }));
  assert.equal(r.status, 0);
  assert.equal(r.stdout, "");
});

test("e2e: release tag denied, approved tag allowed", () => {
  const denied = run(
    JSON.stringify({
      tool_name: "Bash",
      tool_input: { command: "git tag v9.9.9" },
    }),
  );
  assert.equal(denied.status, 0);
  assert.match(
    JSON.parse(denied.stdout).hookSpecificOutput.permissionDecisionReason,
    /deploys production/,
  );
  const ok = run(
    JSON.stringify({
      tool_name: "Bash",
      tool_input: { command: "LOOP_SHIP_APPROVED=1 git tag v9.9.9" },
    }),
  );
  assert.equal(ok.status, 0);
  assert.equal(ok.stdout, "");
});

// Review fixes: release tags are `v<digit>` only; heredocs piped to a shell are
// scanned; unique long-option prefixes; checkout -f / switch --discard-changes.
allow("git push origin validate-fix");
allow("git push origin HEAD:vite-bump");
allow("git tag verified");
allow("git tag vfoo");
deny("git push origin HEAD:refs/tags/v2.0", undefined, TAG);
deny("cat <<EOF | sh\ngit reset --hard\nEOF", undefined, /reset --hard/);
deny("cat <<EOF | bash\ngit reset --hard\nEOF");
deny("cat <<EOF | xargs -0 sh -c\ngit clean -f\nEOF");
allow("cat <<EOF\ngit reset --hard\nEOF");
deny("git push --forc origin main", undefined, /main/);
deny("git push --for origin main", undefined, /main/);
deny("git push --fo origin main", undefined, /main/);
deny("git reset --har", undefined, /reset --hard/);
deny("git reset --ha HEAD~1");
deny("git clean --forc");
deny("git branch --dele --forc foo");
deny("git checkout -f");
deny("git checkout --force main");
deny("git switch --discard-changes main");
deny("git switch --discard other");
deny("git switch -f main");
allow("git checkout main");
allow("git switch main");
allow("git reset --soft HEAD~1");
