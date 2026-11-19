# Loop tooling

Support files for the build loop described in `docs/agents/loop.md`.

- `mission.schema.json`: the contract for a feature's `mission.json`.
- `mission-template.html`: the mission page. A static, client-side page that renders from an embedded JSON block.
- `render_mission.mjs`: validates `mission.json`, inlines evidence images as `data:` URIs and writes `mission.html`. Node 24, no dependencies.
- `example.mission.json` and `example-evidence/`: a realistic mid-Verify mission to try the renderer on.

Render a mission:

```
node scripts/loop/render_mission.mjs .scratch/missions/<issue>-<slug>
```

Mission folders live in `.scratch/missions/<issue>-<slug>/` (gitignored) and hold `mission.json`, `mission.html` and `evidence/`. Evidence paths in `mission.json` resolve relative to that folder.

The renderer exits 1 with a list of problems when `mission.json` breaks the schema, and warns on missing images or output over 12 MB.

Publishing goes through the Artifact tool using the rendered `mission.html`. Pass the SAME file path on every republish so the URL stays stable.

Tests for the plan checker: `node --test "scripts/loop/*.test.mjs"`, or `make test-harness` (it also runs the hook tests).
