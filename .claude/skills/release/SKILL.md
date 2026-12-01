---
name: release
description: 'Owner-only. Runs after the owner says ship for a specific `loop` issue: tags the next release, watches the production deploy, checks health and closes the issue.'
disable-model-invocation: true
---

# Ship

Stage 5 of the loop. Shared rules: [docs/agents/loop.md](../../../docs/agents/loop.md).

Mission folder: `.scratch/missions/<issue>-<slug>/`. Change it only with `node scripts/loop/mission.mjs <command> <dir> …`, which re-renders `mission.html`. "Republish" means the Artifact tool on `<dir>/mission.html` with the SAME file path every time. No Artifact tool: give the owner the absolute path of `mission.html`.

## Steps

1. **Confirm the gate.** The owner must have said ship for THIS issue in this conversation, and `mission.json` must be at `stage: "verify"` with `gates.ship` pending. Otherwise stop and say what is missing. Never create a `v*` tag unasked, not even to test the pipeline.
2. **Pick the version.** `git fetch --tags origin`, then `git tag --list 'v*' --sort=-v:refname | head -1`. Bump the patch: `v1.4.2` becomes `v1.4.3`.
3. **Tag main's head** (the commit staging verified). Check `git rev-parse HEAD` matches `origin/main`, then:
   `LOOP_SHIP_APPROVED=1 git tag vX.Y.Z && LOOP_SHIP_APPROVED=1 git push origin vX.Y.Z`
   A hook blocks `v*` tags without that prefix. Never work around it any other way.
4. **Watch the deploy.** `gh run list --workflow "Deploy Production" --limit 1`, then `gh run watch <id> --exit-status`.
5. **Check health.** `curl -fsS https://jarvis-assist.help/api/health`. On any failure: stop, tell the owner, and use `/production-debug`. Do not retag.
6. **Close out.** Close the issue with a comment linking the mission page: `gh issue close <n> --comment "Shipped as vX.Y.Z. Mission: <url>"`. Cloud sessions lack GraphQL, so there use REST: `gh api repos/aasish-r/jarvis/issues/<n>/comments -f body=...`, then `gh api -X PATCH repos/aasish-r/jarvis/issues/<n> -f state=closed`.
   Then `mission.mjs stage <dir> shipped`, `gate <dir> ship approved`, `clear-ask <dir>` and `log <dir> "Shipped as vX.Y.Z."`, and republish.
