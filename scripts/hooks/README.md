# Claude Code hooks

`guard-bash.mjs` is a `PreToolUse` hook for the `Bash` and `PowerShell` tools, registered in `.claude/settings.json`. Many agents share this repo, its stash stack and its `main` branch, so it denies commands that destroy shared work, and gives a safe alternative instead:

- force-pushing or deleting `main` (`git push -f`/`--force-with-lease` to main, or with no ref while on main; `+main`; `:main`);
- `git reset --hard`, `git clean -f`, `git branch -D`, and discarding the whole tree (`git checkout .`, `git restore .`);
- a bare `git stash`, `stash pop`/`drop`/`clear`, and index refs. Use `git stash push -m <tag>` and `git stash apply <sha>`;
- `rm -rf` aimed at `/`, `~`, `.`, `..`, `*`, `.git` or the repo root (or any ancestor of it);
- creating or pushing a release tag (`v<digit>…`, e.g. `v1.2.3`; branches such as `validate-fix` are fine). A pushed `v*` tag deploys production;
- `git checkout -f` / `--force` and `git switch --discard-changes` (whole-tree discard).

Long options match by unique prefix in git, so `--forc` and `--har` are treated as `--force` and `--hard`. A heredoc piped to a shell, `xargs` or `eval` is scanned rather than skipped.

**`LOOP_SHIP_APPROVED`:** a release tag is allowed only when that same command segment starts with `LOOP_SHIP_APPROVED=1`, e.g. `LOOP_SHIP_APPROVED=1 git push origin v1.4.2`. Only the ship skill may write that, and only after the owner says ship (`docs/agents/loop.md`). Exporting the variable or prefixing another segment does not count. This is a deliberate speed bump against accidents, not a security boundary: anything able to type that prefix can tag, and the hook is best-effort parsing that can be evaded by a determined caller.

The hook needs Node and no dependencies, so it runs the same in Git Bash on Windows and in Linux cloud sessions. On any parse error it allows the command and prints nothing: a guard must never brick a session. Run the tests with `node --test scripts/hooks` (the local `package.json` points `main` at the test file, because Node 22+ runs a directory argument as a module rather than searching it).
