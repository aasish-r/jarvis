# Assistant long-term memory: what shipped products and memory layers actually do

**Research date:** 2026-10-27. **Question:** how should Jarvis let the Assistant learn and store durable facts
("the maid comes Tuesdays and Fridays around 10am", "I hate morning meetings"), show them to the user, let the
user edit/delete them, and inject them into turns without prompt bloat?

**Method:** primary sources only where possible — vendor docs and help centers, first-party engineering posts,
source repos, and papers. Claims that could not be traced to a primary source are marked **(secondary)**.
Memory features changed repeatedly in 2025–2026, so each product section notes what changed and when; where a
product has two coexisting experiences (legacy vs new), both are described.

**One-line answer from the evidence:** every mature product converged on *background synthesis of a small number
of provenance-bearing facts, injected selectively* — and every product that shipped an editable "memory list"
spent the next release building reconciliation, history, and "where did this come from" UI around it.

---

## A. Shipped product memory UX

### ChatGPT: saved memories → "dreaming"

OpenAI's own retrospective is the clearest account of what goes wrong. Memory launched in April 2024 (announced
2024-02-13 as a test) as **saved memories**: written during the conversation, triggered only by strong cues, and in
practice "like talking to someone who took a few notes, but still forgot everything that wasn't written down"; saved
memories "tend to go stale over time and eventually become incorrect or irrelevant"
([OpenAI, "Dreaming", 2026](https://openai.com/index/chatgpt-memory-dreaming/)).

April 2025 added **chat-history referencing** (the user-facing toggle is "Reference chat history") plus the first
version of **dreaming**: a background process that curates memory from chat history and synthesizes the model's
memory state, so context that occurred naturally — without an explicit "remember this" — can be captured. 2026's
release is described as "Dreaming V3": a reviewable **memory summary** page, correction in place, and instructions
about topics to raise and when ([dreaming post](https://openai.com/index/chatgpt-memory-dreaming/)). OpenAI frames
memory quality as three objectives: carry forward useful context, follow preferences and constraints, and
**stay current over time** (their example: revise "you're going to Singapore in July" into "you went to Singapore
in July 2026"). It also says recent work cut the compute to serve dreaming to Free users by ~5x.

What is stored and where it comes from (current help center, fetched 2026-10-27): past chats, saved memories,
custom instructions, files in Library, and content from connected apps such as Gmail
([ChatGPT Help, "Memory in ChatGPT"](https://help.openai.com/en/articles/8590148-memory-in-chatgpt)). The surface:

- **Memory summary** — a high-level view of what ChatGPT may use; it "does not necessarily include every detail or
  source". The user can type a correction, highlight text to correct, choose **"Don't mention this again"**, or
  **"Delete and turn off memory"**. "Don't mention this again" only reduces future references; it does not delete
  the source ([same](https://help.openai.com/en/articles/8590148-memory-in-chatgpt)).
- **Sources under a response** — a past chat, saved memory, custom instruction, file, or connected email that
  contributed to personalization, with per-source actions (correct/delete a memory, delete a referenced chat, mark
  relevant/not relevant). OpenAI explicitly warns sources "may not show every factor that shaped a response".
- **Saved memories** (legacy) — an explicit list that is stored separately from chat history; deleting the
  originating chat does not delete the memory, and deleting a memory does not remove the text from past chats.
  Controls can include search, sorting, automatic prioritization, and version history.
- **Scope controls** — memory on/off globally; per-chat **memory off** via the "+" menu before the first message
  (locked after it starts); **temporary chat** (with "Unpersonalized" option) that neither uses nor creates
  memories; **project-only memory** so a project's chats reference only that project; locked chats have their own
  rules ([help center](https://help.openai.com/en/articles/8590148-memory-in-chatgpt)).

Failure modes on the record: a November 2025 report described users losing saved memories in a memory-related
deletion incident **(secondary:** [India Today](https://www.indiatoday.in/technology/news/story/chatgpt-memory-glitch-how-to-protect-data-restore-history-if-it-is-deleted-2816831-2025-11-10)**)**.

**Read:** explicit saving is a recall failure; the industry moved to always-on background synthesis; the UI problem
shifts from "make a list" to "explain which fact, from where, is currently believed".

### Claude: topics, projects, and a sensitive-topic line

Claude's current memory (fetched 2026-10-27) is **topics**, not a rolling summary: "Claude saves memory as a set of
individual topics as you chat, rather than summarizing conversations after they end" — and it saves on its own,
though the user can also say "remember this" ([Claude Help, "Use Claude's chat search and memory",
updated 2026](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context)).
The legacy experience (still used by some Team/Enterprise orgs) *did* summarize: a synthesis updated every 24 hours
plus a per-project summary. The replacement is deliberately atomized — a signal that per-topic records beat prose.

Scope is layered:

- **Project memory** — each project has its own memory; inside a project Claude uses that project's memory plus
  non-project memory but never another project's; new memory saves to the project, and "Use account memory" can be
  turned off to keep a project sealed.
- **Per-chat memory off** — a "Memory" toggle in the "+" menu, set before the first message and immutable after;
  the chat still appears in history and can be found by search, but neither uses nor adds memory.
- **Incognito** — not saved to history or memory.
- **Pause vs Reset** — pause keeps memory but stops using/writing it; reset permanently deletes all memories
  including project memories ([same](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context)).

What is remembered is candidly preference-shaped: role/projects/professional context, people and places,
communication and working style, technical preferences, project details. Two hard rules matter for a
health-and-life product:

- **Sensitive topics are off by default** — health, race, ethnicity, religious beliefs, politics, gender identity
  and similar are not stored unless the user opts in ("Include sensitive topics in memory"), and turning it off
  removes already-saved sensitive items.
- **A never-save list even on request** — government ID numbers, criminal history, financial account numbers, and
  immigration status are never saved to memory; Claude says so when it can't.

The user-facing management surface is deliberately small: **Settings → Your Claude → Your memory → Manage → Topics**;
select a topic to read it, edit it, or delete it, and "fix something in one topic and the change applies to every
conversation from then on". Memory can also be changed conversationally ("remember/change/forget"). Chat search is a
separate, RAG-shaped feature that appears as tool calls and returns **citations to the original chats**, with the
option to delete those chats. Memory import/export from other AI tools is experimental.

Two retention gaps worth copying *around*: deleting a conversation does not remove memory entries generated from it,
and memory entries are included in data exports — **derived memory outlives its source** unless you design otherwise
([same](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context)).

### Google Gemini: "Personal context", chat memory, and a memory summary

Gemini splits the same problem into two surfaces. **Personal context** holds info the user asked Gemini to save:
added manually (Settings → Personal context → Add → Submit, or `gemini.google.com/saved-info`) or by asking Gemini to
remember mid-chat. Items can be viewed, edited, or deleted; responses that used it label **"Your saved info"** under
sources, with the caveat that Gemini "may occasionally make mistakes and display this label incorrectly"
([Gemini Apps Help, "Save info…", fetched 2026-10-27](https://support.google.com/gemini/answer/16413516)).

**Memory of past Gemini chats** is the auto-learned half: Gemini learns from chats to personalize and can suggest
next steps/tools. Deleting what it learned is *not* per-fact: the documented path is to **delete all chats containing
the info** from Gemini Apps Activity and wait for propagation ("there might be a short delay"); with connected apps
you must delete chats *and* disconnect the app, because either alone leaves the other route open
([Gemini Apps Help, "Memory of your past Gemini chats"](https://support.google.com/gemini/answer/16598469)).

2026 added **Memory summary** (US, English, Google AI plan, 18+, Keep Activity on): a view of what Gemini
understands about the user, editable *by prompting* ("Add to my memory that I speak Japanese", "Remove my old phone
number from your memory"), with follow-up questions when ambiguous, plus a **Memory history** chronological record
of changes ([Gemini Apps Help, "View & manage your Memory summary", fetched 2026-10-27](https://support.google.com/gemini/answer/18617127)).
The memory-of-chats feature is not available to under-18 or supervised accounts and not inside Live chats or Gems.

**Google Assistant-era memory** is the cautionary prequel: pre-Gemini Assistant had no genuine durable personal
model — "remember that…" behavior lived close to reminders/notes — and Google is retiring Assistant in favor of
Gemini **(secondary:** [heise, 2026](https://www.heise.de/en/news/Google-is-fully-committed-to-Gemini-and-is-saying-goodbye-to-the-Assistant-10317400.html)**)**.
A memory surface bolted onto an assistant that does not *use* memory in its answers is invisible overhead.

### Apple: no memory list, an on-device index

Apple's approach is the most different and most instructive for a single-user app. Siri AI (announced 2026-06-08;
user beta "later this year") does **personal context understanding across messages, emails, photos** and other apps
via the **Spotlight index** and **App Toolbox**, which run entirely on device, plus **onscreen awareness**
([Apple Newsroom](https://www.apple.com/newsroom/2026/06/apple-introduces-siri-ai-a-profoundly-more-capable-and-personal-assistant/)).
Personal context extends to third-party apps that integrate with Spotlight. Under Private Cloud Compute, "personal
data is not stored nor made accessible to Apple": the index is the retrieval layer, not a separate memory store. A
dedicated Siri app syncs conversation history over iCloud; the 2024 Apple Intelligence launch told the same story
([2024-06-10](https://www.apple.com/newsroom/2024/06/introducing-apple-intelligence-for-iphone-ipad-and-mac/)); Siri AI
expanded languages on 2026-10-26 ([Apple Newsroom](https://www.apple.com/newsroom/2026/10/siri-ai-is-available-in-more-languages-starting-today/)).

Apple's announcement contains no user-facing "what Siri remembers" inventory; facts stay in the source apps and
deletion happens there **(inference from the absence of such a feature, not a stated Apple claim)**. That is a
legitimate design position, not an omission — possible only because Apple owns the data sources.

### Amazon Alexa / Alexa+: memory as notes, shared by the account

Alexa+ ships **"Remember This"**: the user asks Alexa to create a note ("Remember my friend's birthday"), retrieves
it conversationally ("What did I ask you to remember last week?"), updates it by asking, and can "go to and archive
your stored notes in the Alexa app"; it is "primarily a conversation only experience"
([Amazon help mirror, fetched 2026-10-27](https://digprjsurvey.amazon.co.uk/csad/help/node/TyCw3gp8fy2WzKtWxi)).
Amazon's feature page adds the personalized half: remember things about you or your family ("you're a vegetarian and
your partner is gluten-free"), recall details from uploaded documents, hold conversation context across devices, and
learn routine preferences ("always put a 30-minute buffer before yoga class")
([About Amazon, "What can Alexa+ do?", updated 2026-07-24](https://www.aboutamazon.com/news/devices/new-alexa-top-features)).

Two properties matter for a household product, and they cut opposite ways for Jarvis:

- **No per-person scope** — "Notes are available to anyone using a supported Alexa-enabled device logged into the
  account" ([help mirror](https://digprjsurvey.amazon.co.uk/csad/help/node/TyCw3gp8fy2WzKtWxi)). One household
  account means one shared memory.
- **Archiving, not deleting, is the documented action** in that help page — weak forget semantics for personal facts.

### Cross-product summary

| | What is stored | Extraction | Surface | Edit/delete | Notable gap |
|---|---|---|---|---|---|
| ChatGPT | summary beliefs + legacy item list; sources = chats, files, Gmail | background "dreaming" + explicit saves | memory summary, per-response sources, saved-memories list | correct summary text per item, "don't mention again", delete+turn off; delete chat ≠ delete memory | summary may omit/misstate; sources incomplete |
| Claude | per-topic records; per-project memory | auto on chat + "remember this" | Topics list, per-project memory, chat-search citations | edit/delete topic; pause vs reset; per-chat off before first message | deleting a chat doesn't delete derived memory |
| Gemini | Personal context items; chat-derived personalization; memory summary | explicit + auto from chats | saved-info list, memory summary + history | per-item for saved info/summary; chat-derived requires deleting all chats | propagation delay; "may display label incorrectly" |
| Apple | on-device index over user's apps, not a separate store | system index (Spotlight/App Toolbox) | answers; no memory list | in source apps | no user-visible memory inventory |
| Alexa+ | conversation notes; preferences | conversational "remember" + inferred preferences | conversation; notes in Alexa app | update conversationally; archive in app | account-wide, no per-person scope |

---

## B. Developer and memory-layer patterns

### Where the API layer stands

The model API ships **state**, not memory. OpenAI's Responses/Conversations APIs persist items under a durable
conversation id (or chain with `previous_response_id`); responses are retained 30 days by default, conversation items
have no such TTL, and prior input tokens are still billed — but there is no first-party extraction, salience, or
user-facing memory concept ([OpenAI, "Conversation state"](https://platform.openai.com/docs/guides/conversation-state)).

Claude is the mirror image: a **memory tool** (`memory_20250818`) exists, but it is client-side — Claude requests file
operations under `/memories` (view, create, str_replace, insert, delete, rename) and the application executes them
against its own storage. Claude checks memory before starting a task and reads files back on demand: **just-in-time
retrieval** to keep active context focused
([Anthropic, "Memory tool"](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool)). Implementers
must strip sensitive data before writing, cap file size and `view` output, and **delete memory files not accessed in a
long time**; MCP standardizes transport, not memory semantics.

The broader doctrine: context has diminishing returns ("context rot"), so aim for "the smallest possible set of
high-signal tokens", keeping **lightweight identifiers** and loading data just in time
([Anthropic, context engineering, 2025-09-29](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)).

### Memory types and formation timing

LangMem's taxonomy is the cleanest: **semantic** (facts/preferences) / **episodic** (past experiences) / **procedural**
(behavior rules), with two semantic shapes — a **profile** (one document representing current state, updated in place,
"easy to present to a user for manual editing") and a **collection** (unbounded searchable records reconciled on
write). Formation is **hot path** (during conversation; immediate, adds latency) or **background/subconscious**
(reflect after; no latency cost, better recall) ([LangMem, fetched 2026-10-27](https://langchain-ai.github.io/langmem/concepts/conceptual_guide/)).
Relevance is not just similarity: combine it with **importance** and **strength** (recency/frequency). The extraction
tradeoff: over-extraction reduces precision, under-extraction reduces recall.

### Mem0: the 2025 four-operation pipeline and its 2026 reversal

Mem0's 2025 paper described extracting and consolidating salient facts into a compact store, optionally with a graph,
claiming large token/latency savings and ~26% relative LLM-as-judge improvement over OpenAI's memory on LOCOMO
([arXiv:2504.19413](https://arxiv.org/abs/2504.19413)) — the familiar design where an LLM decides to add, update,
delete, or ignore.

The current README documents a **2026 reversal**: "**Single-pass ADD-only extraction** — one LLM call, no
UPDATE/DELETE. Memories accumulate; nothing is overwritten", plus entity linking, multi-signal retrieval (semantic +
BM25 + entity), and temporal reasoning. Reported: LoCoMo 92.5 (from 71.4), LongMemEval 94.4, ~7K tokens per query,
sub-second p50 ([mem0 README](https://github.com/mem0ai/mem0)) — but the README warns these include managed-platform
"proprietary optimizations", so treat cross-library benchmarks as directional. The direction matters: **stop letting
an LLM rewrite history; keep append-only facts and resolve recency at retrieval.**

### Letta / MemGPT: OS-inspired paging, then a git-backed memory filesystem

MemGPT's contribution was framing memory as **virtual context management**: hierarchical tiers and paging between
"fast" context and "slow" storage, with interrupts so the agent can manage its own memory tiers, evaluated on
document analysis and multi-session chat ([arXiv:2310.08560](https://arxiv.org/abs/2310.08560)). By late 2026 Letta's
current memory model is a **git-backed memory filesystem (MemFS)** the agent can inspect and edit, shared across its
conversations; `/remember` teaches it explicitly, `/init` bootstraps, `/doctor` audits placement/duplication/prompt
token usage, and **"dreaming"** runs background subagents that review recent conversations and consolidate lessons
without interrupting work — configurable to run after N steps or on compaction, with an optional second
"agent reviews before applying" pass ([Letta docs, "Memory & dreaming", fetched 2026-10-27](https://docs.letta.com/configuration/memory)).
Memory size is explicitly quota'd (5 MiB Free / 50 MiB Pro per repository) and the docs tell the agent to keep
durable knowledge in memory and push bulk data elsewhere. Two convergences with OpenAI: the word *dreaming* for
background consolidation, and the acceptance that memory is a **bounded, versioned artifact**, not an unbounded
vector pile.

### Zep / Graphiti: bi-temporal facts, invalidate rather than delete

Graphiti builds **temporal context graphs** in which facts are edges with validity windows ("Kendra loves Adidas
shoes (as of March 2026)"), entities have evolving summaries, and everything traces back to ingested **episodes**
as provenance. "When information changes, old facts are invalidated — not deleted. Query what's true now, or what
was true at any point in time." Retrieval is hybrid semantic + BM25 + graph traversal; contradiction handling is
automatic fact invalidation with temporal history preserved ([Graphiti README, fetched 2026-10-27](https://github.com/getzep/graphiti)).
The accompanying paper claims 94.8% vs 93.4% on Deep Memory Retrieval against MemGPT, and up to 18.5% accuracy gain
with 90% lower latency on LongMemEval ([arXiv:2501.13956](https://arxiv.org/abs/2501.13956)) — again self-reported
vendor benchmarks, but the bi-temporal model is the strongest published answer to staleness and conflict. Note the
repo's own warning: its reference MCP/REST servers have "no authentication, no authorization, and no prompt-injection
protection", deliberately, and are not for untrusted networks.

### Extraction and reflection lineage

- **Generative Agents** stored a natural-language record of experiences, synthesized **reflections**, and retrieved
  dynamically via a recency/importance/relevance composite that is still the baseline; ablations showed observation,
  planning, and reflection each contribute ([arXiv:2304.03442](https://arxiv.org/abs/2304.03442)).
- **A-MEM** (NeurIPS 2025) follows Zettelkasten: each memory is a structured note linked to related notes, and adding
  one can **evolve** existing notes' representations — memory *organization*, not storage, is where quality comes from
  ([arXiv:2502.12110](https://arxiv.org/abs/2502.12110)).
- Through-line: extraction is table stakes; **linking, reflection, and recency resolution** are where systems earn it.

### What breaks: staleness, conflict, poisoning, privacy

- **Staleness** is the named enemy in every first-party post: OpenAI's third eval objective is staying current; Mem0
  moved to temporal reasoning; Graphiti invalidates rather than deletes; Anthropic says expire unused memory files.
- **Conflict** wants a temporal model, not a merge prompt: an LLM told to "UPDATE or DELETE" may erase the older fact
  you need for "what was I doing before…"; Mem0's ADD-only change and Graphiti's validity windows fix exactly that.
- **Poisoning** is proven. AgentPoison backdoors agent memory/RAG at >80% attack success with <0.1% poison and <1%
  benign impact, with no model training ([arXiv:2407.12784](https://arxiv.org/abs/2407.12784)); "SpAIware" documented
  persistent-memory attacks where untrusted interactions influence later sessions **(**peer-reviewed;
  [ScienceDirect, 2025](https://www.sciencedirect.com/science/article/abs/pii/S0167739X25002894)**)**. Any auto-write
  path is a durable-influence channel.
- **Privacy and regulation.** GDPR Art. 17 gives a right to erasure "without undue delay" when data is no longer
  necessary, consent is withdrawn, or processing is unlawful ([Art. 17](https://gdpr-info.eu/art-17-gdpr/); official
  [Regulation (EU) 2016/679](https://eur-lex.europa.eu/eli/reg/2016/679/oj)). The tension is **derived data**: memory
  entries are not the conversation and not "the file the user deleted" — exactly the gap Claude and OpenAI describe.
  Products answer with a never-save list (Claude), retention windows (OpenAI 30 days), and pause/reset (both).

---

## C. What this implies for Jarvis

Eleven takeaways, each traced to the evidence above and to the repo rule that the product gets more powerful by
making a few primitives do more, never by adding modes, screens, nouns, or confirmations.

1. **Do not add a memory store. Make the existing records the memory.** Jarvis already owns `learnings` (distilled
   lesson + dated `evidence` with `followed/drifted/noticed` polarity, archived not hard-deleted), `guidelines`
   (standing rules, optional day-of-week mask, `is_hard`), `profiles` (typed body facts), `notes`, and
   `timetable`/`events`. Apple's design proves the alternative works: personal context is a retrieval layer over
   the user's own data via an on-device index, with **no separate memory list** ([Apple Newsroom](https://www.apple.com/newsroom/2026/06/apple-introduces-siri-ai-a-profoundly-more-capable-and-personal-assistant/)).
   Everything below is written as if a `memories` noun *does not exist*, because once it exists it will need its own
   page, scope, conflict rules, and reconciliation UI — the exact CRUD surface LangMem, Mem0, and Zep each grew.
2. **Route the two example facts to different homes, because they are different kinds of thing.**
   "The maid comes Tuesdays and Fridays around 10am" is actionable, recurring, date-bearing data: it belongs in a
   recurring schedule/event (timetable/events, or a guideline with a day mask) where it can block time, notify, and
   drift when the schedule changes. "I hate morning meetings" is a preference: it belongs in a guideline or a
   learning, consumed when planning. Alexa+ demonstrates the split at the extreme: routines and calendar preferences
   are learned into behavior ("always put a 30-minute buffer before yoga class"), while "Remember this" notes are
   separate artifacts ([About Amazon](https://www.aboutamazon.com/news/devices/new-alexa-top-features)). A single
   memory blob holding both is what makes every product's edit UI confusing.
3. **Auto-capture in the background; do not train the user to type "remember this".** Every shipped product moved
   from explicit saving toward background synthesis because explicit saving under-recalls: ChatGPT's saved memories
   "relied on strong cues", Claude now saves topics on its own, and OpenAI's fix was a background process
   ([dreaming post](https://openai.com/index/chatgpt-memory-dreaming/)). Jarvis already has the right trigger —
   extraction runs off journal/reflection input, not chat turns — so extend that loop to preference-shaped
   observations instead of adding a chat-time memory mode. Explicit "remember this" can keep working conversationally,
   but it must create the same records the background extractor creates.

4. **Inject a small, bounded digest plus on-demand retrieval; never paste the store.** The current
   `active_learnings_context` — up to 8 active learnings with their 3 most recent evidence items, serialized into
   the extraction prompt — is the correct shape, and it matches how Claude surfaces topics and how Anthropic frames
   the goal: "the smallest possible set of high-signal tokens" with lightweight identifiers loaded just in time
   ([context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents),
   [memory tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool)). The assistant should
   be able to *ask for more* (a capability that searches surviving records) rather than have everything pushed in.
   Prompt bloat is not fixed by better summarization; it is fixed by not injecting what the turn does not need.
5. **Budget retrieval by recency, importance, and strength — not only similarity.** LangMem's recall formula
   (similarity + importance + strength-as-recency/frequency) and Generative Agents' composite
   (recency/importance/relevance) both beat pure embeddings, and Jarvis's records already carry the needed signals:
   `updated_at`, evidence counts, `is_hard`, day masks ([LangMem](https://langchain-ai.github.io/langmem/concepts/conceptual_guide/),
   [Generative Agents](https://arxiv.org/abs/2304.03442)). A SQL score over active records plus tag/domain filters
   will outperform a vector store at Jarvis's scale; add embeddings only when record counts make lexical retrieval
   demonstrably fail, not before.
6. **Store time and provenance on every durable fact; supersede, don't overwrite.** OpenAI's third memory objective
   is literally "stay current over time"; Graphiti gives facts validity windows and invalidates instead of deleting;
   Mem0 abandoned LLM-driven UPDATE/DELETE in favour of append-only facts with temporal ranking
   ([dreaming](https://openai.com/index/chatgpt-memory-dreaming/), [Graphiti](https://github.com/getzep/graphiti),
   [Mem0](https://github.com/mem0ai/mem0)). Jarvis is already aligned on the delete side (`DELETE /learnings` and
   `DELETE /guidelines` archive). Keep that, add "as of" dating to any preference that can change, and make conflict
   resolution a **write-path invariant** (new fact supersedes old, old retained for history) rather than a UI prompt.
7. **Put the edit/delete affordance on the object the user already visits, and show provenance where the fact is
   used.** The 2026 consensus is not "a memory page"; it is *citation*: ChatGPT shows sources under a response,
   Claude cites original chats, Gemini labels "Your saved info"
   ([ChatGPT help](https://help.openai.com/en/articles/8590148-memory-in-chatgpt),
   [Claude help](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context),
   [Gemini help](https://support.google.com/gemini/answer/16413516)). So: edit a preference in the conversation that
   raised it or on the existing Learnings/Guidelines surface, and when a fact is used, say which record it came from.
   A dedicated memory screen would be a second surface explaining the first.

8. **"Forget" must be defined once, globally, and implemented at write time.** The recurring industry bug is that
   derived memory outlives its source: ChatGPT says deleting a chat does not delete a separate saved memory; Claude
   says memory from a deleted conversation remains; Gemini's documented way to forget chat-derived info is to delete
   *all* relevant chats ([help centers above](https://help.openai.com/en/articles/8590148-memory-in-chatgpt)). Jarvis
   controls its own database, so it can do better: every derived record should carry its source link and cascade on
   source deletion, or the product should refuse to derive records from content it cannot link. This is a data-model
   decision to make before the first auto-captured preference ships, not a UI feature to bolt on.
9. **Keep an explicit never-save list and keep health data in typed domains.** Claude does not store sensitive
   categories by default (health, race, religion, politics, gender identity) and never stores government IDs,
   criminal history, financial account numbers, or immigration status even when asked; OpenAI steers away from
   remembering health details unless explicitly asked
   ([Claude help](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context),
   [OpenAI 2024](https://openai.com/index/memory-and-new-controls-for-chatgpt/)). Jarvis's core domain *is* health,
   so auto-memory must not become a shadow health record: mood, sleep, weight, and mental-health observations belong
   in typed domains with their own deletion semantics, and free-text extraction should default to *not* duplicating.

10. **Treat captured content as untrusted data on write, and as data — never instructions — when injected.**
    AgentPoison shows memory/RAG poisoning is practical (>80% success at <0.1% poison) and SpAIware showed persistent
    memory as an exfiltration vector ([AgentPoison](https://arxiv.org/abs/2407.12784),
    [ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S0167739X25002894)); Graphiti's own servers
    refuse to claim prompt-injection protection. For a single-user Jarvis importing web/email content: a stored
    preference can shape behavior only if the user authored or confirmed it; anything from third-party content is
    context, not policy. Cheap now, expensive later — memory survives the session.

11. **Make it auditable for free, and prefer lists over prose.** ChatGPT exposes memory version history; Gemini shows
    a Memory history; Claude shows topics rather than a summary
    ([ChatGPT help](https://help.openai.com/en/articles/8590148-memory-in-chatgpt),
    [Gemini help](https://support.google.com/gemini/answer/18617127)). Jarvis already emits Effects on every domain
    write and keeps an audit domain, so "what changed" is a projection of existing records. Prefer a deterministic,
    grouped list generated from records over an LLM-written memory summary: an editable summary unmoored from records
    becomes a second, staler source of truth.

**The meta-takeaway:** memory is not a new module; it is a property of records the product already owns — how they
are extracted, dated, scoped, retrieved, and cited. The feature that looks like "just one more screen" is the one
that costs a year of reconciliation UI.

---

## Sources

**Shipped assistants**
- OpenAI: ["Memory and new controls for ChatGPT"](https://openai.com/index/memory-and-new-controls-for-chatgpt/) (2024-02-13, updated);
  ["Dreaming"](https://openai.com/index/chatgpt-memory-dreaming/) (2026);
  Help Center, ["Memory in ChatGPT"](https://help.openai.com/en/articles/8590148-memory-in-chatgpt) (fetched 2026-10-27);
  ["Conversation state" docs](https://platform.openai.com/docs/guides/conversation-state)
- Claude Help Center: ["Use Claude's chat search and memory"](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context) (fetched 2026-10-27);
  ["Importing and exporting your memory"](https://support.claude.com/en/articles/12123587-importing-and-exporting-your-memory-from-claude)
- Gemini Apps Help: ["Save info and reference past chats"](https://support.google.com/gemini/answer/16413516);
  ["Memory of your past chats"](https://support.google.com/gemini/answer/16598469);
  ["Memory summary"](https://support.google.com/gemini/answer/18617127) (all fetched 2026-10-27)
- Apple Newsroom: ["Introducing Apple Intelligence"](https://www.apple.com/newsroom/2024/06/introducing-apple-intelligence-for-iphone-ipad-and-mac/) (2024-06-10);
  ["Apple introduces Siri AI"](https://www.apple.com/newsroom/2026/06/apple-introduces-siri-ai-a-profoundly-more-capable-and-personal-assistant/) (2026-06-08);
  ["Siri AI is available in more languages"](https://www.apple.com/newsroom/2026/10/siri-ai-is-available-in-more-languages-starting-today/) (2026-10-26)
- Amazon: ["About Remember This with Alexa+" help](https://digprjsurvey.amazon.co.uk/csad/help/node/TyCw3gp8fy2WzKtWxi) (mirror, fetched 2026-10-27);
  ["What can Alexa+ do?"](https://www.aboutamazon.com/news/devices/new-alexa-top-features) (updated 2026-07-24)

**Developer primitives and memory layers**
- Anthropic: ["Memory tool"](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool);
  ["Effective context engineering for AI agents"](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) (2025-09-29)
- LangMem: ["Long-term Memory in LLM Applications"](https://langchain-ai.github.io/langmem/concepts/conceptual_guide/)
- Mem0: [README](https://github.com/mem0ai/mem0); [paper arXiv:2504.19413](https://arxiv.org/abs/2504.19413); [benchmarks](https://mem0.ai/research)
- Letta: ["Memory & dreaming"](https://docs.letta.com/configuration/memory); [MemFS](https://docs.letta.com/concepts/memfs); [MemGPT, arXiv:2310.08560](https://arxiv.org/abs/2310.08560)
- Zep / Graphiti: [Graphiti README](https://github.com/getzep/graphiti); [Zep paper, arXiv:2501.13956](https://arxiv.org/abs/2501.13956)

**Research and risk**
- [Generative Agents, arXiv:2304.03442](https://arxiv.org/abs/2304.03442); [A-MEM, arXiv:2502.12110](https://arxiv.org/abs/2502.12110);
  [AgentPoison, arXiv:2407.12784](https://arxiv.org/abs/2407.12784)
- [SpAIware persistent-memory attack, ScienceDirect 2025](https://www.sciencedirect.com/science/article/abs/pii/S0167739X25002894);
  GDPR Art. 17 [text](https://gdpr-info.eu/art-17-gdpr/), [official regulation](https://eur-lex.europa.eu/eli/reg/2016/679/oj)

**Secondary (flagged in text):** [India Today, "ChatGPT memory glitch" (2025-11-10)](https://www.indiatoday.in/technology/news/story/chatgpt-memory-glitch-how-to-protect-data-restore-history-if-it-is-deleted-2816831-2025-11-10);
[heise, Google retiring Assistant for Gemini (2026)](https://www.heise.de/en/news/Google-is-fully-committed-to-Gemini-and-is-saying-goodbye-to-the-Assistant-10317400.html)
