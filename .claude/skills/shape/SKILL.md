---
name: shape
description: Use when the owner asks for a feature, enhancement or change in behaviour ("add...", "make Jarvis...", "I want..."), before any code or plan exists. Turns the idea into an owner-approved brief and a `loop` issue. Not for bug fixes (use /diagnosing-bugs or /production-debug).
---

# Shape

Stage 1 of the build loop. Contract, sizes table and status words: `docs/agents/loop.md`. Read its "1. Shape" section and the "Powerful but simple" rule in `AGENTS.md` first. Your job is to push back and ask hard questions. Never just transcribe the idea. The owner must understand what they are approving.

1. **Read the code first.** Read the touched domains' `backend/app/domains/<d>/README.md`, the `GLOSSARY.md` terms, `backend/app/ai/capabilities/coverage.py` and the relevant `frontend/src/pages/`. Code beats docs. When they disagree, trust the code and note the drift for Verify (it goes in the brief and the mission log).
2. **Size it** S, M or L using the table in loop.md. Tell the owner the size and why in one or two sentences.
3. **M and L: start research now, before the interview.** Launch the `Agent` tool with `model: "sonnet"` and `run_in_background: true`. Brief it: find 3 (M) or 3-5 (L) similar real products; for each return `product`, `idea`, `verdict` (`steal` / `avoid` / `note`) and `url`; look for patterns to borrow, not feature parity. Its results go in `brief.research`.
4. **Interview the owner.** ONE question per message. Always include your recommended answer and why. Prefer multiple choice (the AskUserQuestion tool works; put the recommended option first). Walk decisions in dependency order. Do not ask what the code can answer.
5. **Challenge every idea** against "Powerful but simple": can an existing primitive do it? Does it add a mode, screen, noun or confirmation? If the idea is weak, say so plainly and say why. When the owner is vague, state what you think they mean and ask whether that is right.
6. **Offer 2-3 approaches** with trade-offs. Cite the research once it returns. Recommend one and say why.
7. **Write the brief**:
   - the problem, one paragraph;
   - the chosen approach;
   - acceptance criteria, each `AC1: When <situation>, Jarvis <observable behaviour>`, checkable from outside. "Fast" and "intuitive" are not criteria;
   - out of scope;
   - the size.
8. **Create the issue** labelled `loop`: `gh issue create --label loop --title "<title>" --body-file <file>`. Where `gh` GraphQL is unavailable (Claude Code cloud sessions), use REST: `gh api repos/aasish-r/jarvis/issues -f title=... -f body=... -f 'labels[]=loop'`, or the GitHub MCP `issue_write` tool.
9. **Create the mission.** Write `.scratch/missions/<issue>-<slug>/mission.json` (`<slug>`: the title in kebab-case, e.g. `531-goal-detail`) per `scripts/loop/mission.schema.json`: `stage: "shape"`, `size`, a plain-language `summary` (what changes for the owner and why), `brief` (problem, approaches with one `chosen`, research, acceptance, out_of_scope), `gates.brief: "pending"`, `needs_owner` holding the approval question, and a `log` entry. Then:
   - `node scripts/loop/render_mission.mjs .scratch/missions/<issue>-<slug>`
   - publish `mission.html` with the Artifact tool, always passing the same file path so the URL stays stable (later stages republish it). With no Artifact tool, give the owner the absolute file path.
   - add `Mission page: <url>` to the issue body.
10. **Stop at the gate.** Ask the owner to approve the brief. Do not start Plan until they explicitly approve this brief; earlier or other approvals do not count. On approval, set `gates.brief: "approved"`, clear the `needs_owner` entry, add a log line and republish.

If the owner says "I don't get this", rewrite the summary or brief until they do. That is a defect in your work.

Next stage: `/plan`.
