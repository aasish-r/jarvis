# Loop tooling

Support files for the build loop described in `docs/agents/loop.md`.

- `mission.schema.json`: the contract for a feature's `mission.json`.
- `mission-template.html`: the mission page. A static, client-side page that renders from an embedded JSON block.
- `render_mission.mjs`: validates `mission.json`, inlines evidence images as `data:` URIs and writes `mission.html`. Node 24, no dependencies.
- `mission.mjs`: the stages' way to change `mission.json`. Never hand-edit the JSON.
- `check_plan.mjs`: checks `plan.waves` (owns overlap, task fields, `local_because`, wave order).
- `example.mission.json` and `example-evidence/`: a realistic mid-Verify mission to try the renderer on.

Render a mission:

```
node scripts/loop/render_mission.mjs .scratch/missions/<issue>-<slug>
```

Mission folders live in `.scratch/missions/<issue>-<slug>/` (gitignored) and hold `mission.json`, `mission.html` and `evidence/`. Evidence paths in `mission.json` resolve relative to that folder.

## Updating a mission

`mission.mjs` changes one thing, stamps the real UTC time into `updated` (and into the new `log` entry), checks the result with the renderer's own rules and re-renders `mission.html`. An invalid result is refused and nothing is written. Text comes from argv, so apostrophes and quotes need no escaping.

```
node scripts/loop/mission.mjs log <dir> "Plan approved by the owner."
node scripts/loop/mission.mjs stage <dir> build
node scripts/loop/mission.mjs gate <dir> plan approved          # brief|plan|ship  pending|approved
node scripts/loop/mission.mjs ask <dir> "Ship it?" --rec "Yes: all 8 scenarios pass" --option Ship --option Wait
node scripts/loop/mission.mjs clear-ask <dir>                    # empties needs_owner
node scripts/loop/mission.mjs task <dir> T3 done --branch claude/t3-x --note "fixed staleTime"
node scripts/loop/mission.mjs scenario <dir> S8 pass --notes "Notes refetch on open" --evidence "evidence/s8-open.jpg::Dialog after reopen"
node scripts/loop/mission.mjs doc <dir> docs-site/goals done --change "Describe the goal dialog"   # --change needed for a new page
node scripts/loop/mission.mjs summary <dir> "Goal detail is on staging and every check passes."
```

`--evidence` repeats, and replaces an entry with the same path. Exit 0 done, 1 invalid result or unknown task/scenario id, 2 usage. Whole sections (`brief`, `plan.waves`, `tests.scenarios`) are still written once, by hand, by Shape and Plan; `mission.mjs` covers the updates after that.

The renderer exits 1 with a list of problems when `mission.json` breaks the schema, and warns on missing images or output over 12 MB.

Publishing goes through the Artifact tool using the rendered `mission.html`. Pass the SAME file path on every republish so the URL stays stable.

Tests for the plan checker and `mission.mjs`: `node --test "scripts/loop/*.test.mjs"`, or `make test-harness` (it also runs the hook tests).
