# Triage Labels

Five canonical triage roles map to the label strings in this repo's issue tracker. They sort incoming issues and bugs.

| Role                       | Label in our tracker | Meaning                                  |
| -------------------------- | -------------------- | ---------------------------------------- |
| `needs-triage`             | `needs-triage`       | Maintainer needs to evaluate this issue  |
| `needs-info`               | `needs-info`         | Waiting on reporter for more information |
| `ready-for-agent`          | `ready-for-agent`    | Fully specified, ready for an AFK agent  |
| `ready-for-human`          | `ready-for-human`    | Requires human implementation            |
| `wontfix`                  | `wontfix`            | Will not be actioned                     |

When a skill mentions a role (e.g. "apply the AFK-ready triage label"), use the corresponding label string from this table.

## `loop`

`loop` is not a triage role. It marks a feature in the build loop (`docs/agents/loop.md`): `/shape` adds it when it creates the issue, and the issue stays `loop` until `/release` closes it. A triaged request that becomes a feature goes to `/shape`, which opens its own `loop` issue or relabels this one. See `docs/agents/issue-tracker.md`.
