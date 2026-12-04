"""The reply on a focus pause (#557): one next step and the theme an answer joins.

When the owner answers "What pulled you here?" during a focus block, one model
call turns the answer, the block's title, its attached task titles and the
owner's existing theme labels into:

- one specific next step: a short headline line and one sentence, never shaming;
- the "why" theme to join: an existing label, or a new short label in the
  owner's own phrasing;
- an optional closed coaching reason value (``unclear``, ``too-hard`` …);
- whether to offer splitting one of the block's tasks into steps.

The audit keeps the output honest: a theme that matches an existing label (case
and spacing aside) becomes that exact label, an unknown reason is dropped, and a
split is offered only for a task that is really attached to the block.

This module imports no domain. The mental domain calls it, and mental never
imports coaching, so the coaching core rules and the reason vocabulary are
stated here as plain text (a test pins the vocabulary to coaching's ``Reason``).

``consolidate_theme_labels`` is the second task: the scheduled job hands it the
owner's labels and it names which near-duplicates belong together, keeping one
of the owner's own labels for each group.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from pydantic import BaseModel, Field

from app.ai.llm import LLMClient
from app.ai.runner import LLMTask, Prompt

logger = logging.getLogger(__name__)

#: The closed coaching reason vocabulary (``app.domains.coaching.reasons.Reason``),
#: as plain values so the pause path never imports coaching.
PAUSE_REASONS: tuple[str, ...] = (
    "no-cue",
    "capacity",
    "too-hard",
    "unclear",
    "avoidance",
    "no-longer-matters",
    "context-changed",
    "replaced",
)

#: Longest theme label kept (the ``FocusPause.theme`` column is 120 wide; labels
#: are meant to be a few words).
THEME_MAX_CHARS = 60

REPLY_SYSTEM = (
    "You are Jarvis, a warm personal coach. The owner is in a focus block and just "
    "opened a distracting app or site. Jarvis paused it and asked 'What pulled you "
    "here?'. You get their answer, the block's title and the tasks attached to it.\n\n"
    "Reply with ONE specific next step they can take right now to get back into the "
    "block, built from their answer and the block's task. Make it small and concrete "
    "(e.g. 'Write the three headings you already know' / 'Start with the smallest "
    "one; the rest will follow.').\n"
    "- headline: one short imperative line, at most 10 words, no trailing period.\n"
    "- body: exactly one sentence, kind and practical.\n"
    "Core rules: offer, don't prescribe. No shame mechanics: never scold, never "
    "mention streaks, scores, failure, discipline or wasted time. Do not lecture "
    "about the app. Never invent facts about the owner.\n\n"
    "Also group the answer into a 'why' theme:\n"
    "- theme: if the answer means the same as one of the existing themes, return "
    "that theme EXACTLY as written. Otherwise return a new short label (2-6 words) "
    "in the owner's own phrasing, lower case, taken from their words where you can.\n"
    "- reason: one of " + ", ".join(PAUSE_REASONS) + " when the answer clearly "
    "fits one (unclear = not sure how to start or what to do; too-hard = the work "
    "feels too big or difficult; capacity = tired, hungry, out of energy or time; "
    "avoidance = putting off something unpleasant; no-cue = forgot or drifted on "
    "habit), otherwise null. Never guess.\n"
    "- split_task_id: when the block has tasks and the answer says the work is "
    "unclear, too big or hard to start, the id of the one task worth splitting into "
    "smaller steps; otherwise null.\n\n"
    'Return JSON: {"headline": "...", "body": "...", "theme": "...", '
    '"reason": null, "split_task_id": null}'
)


class PauseTask(BaseModel):
    """A task attached to the interrupted block."""

    id: str
    title: str


class PauseReplyDraft(BaseModel):
    """What the model returns for one pause answer (audited before use)."""

    headline: str
    body: str
    theme: str
    reason: str | None = None
    split_task_id: str | None = None


@dataclass(frozen=True)
class PauseReplyInput:
    answer: str
    block_title: str | None
    tasks: tuple[PauseTask, ...]
    themes: tuple[str, ...]
    #: The app or site that was opened, by display name.
    opened: str | None = None


def _render_reply(payload: PauseReplyInput) -> Prompt:
    task_lines = (
        "\n".join(f"- {task.id}: {task.title}" for task in payload.tasks)
        if payload.tasks
        else "(no tasks attached)"
    )
    theme_lines = (
        "\n".join(f"- {theme}" for theme in payload.themes) if payload.themes else "(none yet)"
    )
    user = (
        f'answer: "{payload.answer}"\n'
        f"block: {payload.block_title or '(no block title)'}\n"
        f"opened: {payload.opened or '(unknown)'}\n"
        f"tasks in the block:\n{task_lines}\n"
        f"existing themes:\n{theme_lines}"
    )
    return Prompt(system=REPLY_SYSTEM, user=user)


_SPACE_RE = re.compile(r"\s+")


def normalise_label(label: str) -> str:
    """The key two labels are compared by: case, spacing and end punctuation aside."""
    return _SPACE_RE.sub(" ", label).strip().strip(".!?,;:'\"").strip().casefold()


def clean_label(label: str) -> str:
    """A label as stored: single-spaced, without wrapping quotes or end punctuation."""
    text = _SPACE_RE.sub(" ", label).strip().strip("'\"").strip().rstrip(".!?,;:").strip()
    return text[:THEME_MAX_CHARS].strip()


def _one_line(text: str) -> str:
    return _SPACE_RE.sub(" ", text).strip()


def _audit_reply(payload: PauseReplyInput, draft: PauseReplyDraft) -> PauseReplyDraft:
    existing = {normalise_label(theme): theme for theme in payload.themes}
    theme = existing.get(normalise_label(draft.theme)) or clean_label(draft.theme)
    if not theme:
        theme = clean_label(payload.answer)
    reason = (draft.reason or "").strip().lower() or None
    if reason not in PAUSE_REASONS:
        reason = None
    task_ids = {task.id for task in payload.tasks}
    split = draft.split_task_id if draft.split_task_id in task_ids else None
    return PauseReplyDraft(
        headline=_one_line(draft.headline).rstrip("."),
        body=_one_line(draft.body),
        theme=theme,
        reason=reason,
        split_task_id=split,
    )


_COMPOSE_REPLY = LLMTask(
    render=_render_reply, response_model=PauseReplyDraft, temperature=0.4, audit=_audit_reply
)


async def compose_pause_reply(llm: LLMClient, payload: PauseReplyInput) -> PauseReplyDraft:
    """One model call: the next step, the theme to join, a reason and a split offer.

    Raises whatever the client raises; the caller treats any failure as "no reply".
    A reply with an empty headline or body is refused the same way.
    """
    logger.info(
        "Composing focus pause reply tasks=%d themes=%d", len(payload.tasks), len(payload.themes)
    )
    draft = await _COMPOSE_REPLY.run(llm, payload)
    if not draft.headline or not draft.body:
        raise ValueError("Pause reply came back empty")
    return draft


# --- consolidating near-duplicate theme labels ------------------------------------

CONSOLIDATE_SYSTEM = (
    "You tidy the owner's 'why I opened a distracting app during focus' themes. "
    "Each theme is a short label in the owner's own words, with how many answers it "
    "holds. Group labels that mean the same thing (near-duplicates such as 'not sure "
    "how to start' and 'didn't know where to start'). Do not merge labels that are "
    "only loosely related. For each group of two or more, keep ONE of the given "
    "labels exactly as written (prefer the one with the most answers) and list the "
    "others it absorbs. Never invent a new label and never reword one.\n\n"
    'Return JSON: {"merges": [{"keep": "<label>", "absorb": ["<label>", ...]}]} '
    "(an empty list when nothing should merge)."
)


class ThemeMerge(BaseModel):
    keep: str
    absorb: list[str] = Field(default_factory=list)


class ThemeMerges(BaseModel):
    merges: list[ThemeMerge] = Field(default_factory=list)


@dataclass(frozen=True)
class ThemeLabels:
    #: ``(label, answer count)`` pairs, most answers first.
    labels: tuple[tuple[str, int], ...]


def _render_consolidate(payload: ThemeLabels) -> Prompt:
    lines = "\n".join(f'- "{label}" ({count})' for label, count in payload.labels)
    return Prompt(system=CONSOLIDATE_SYSTEM, user=f"themes:\n{lines}")


def _audit_merges(payload: ThemeLabels, merges: ThemeMerges) -> ThemeMerges:
    """Keep only merges between real labels; each label is absorbed at most once."""
    known = {label for label, _count in payload.labels}
    claimed: set[str] = set()
    kept: list[ThemeMerge] = []
    for merge in merges.merges:
        if merge.keep not in known or merge.keep in claimed:
            continue
        absorb = [
            label
            for label in dict.fromkeys(merge.absorb)
            if label in known and label != merge.keep and label not in claimed
        ]
        if not absorb:
            continue
        claimed.add(merge.keep)
        claimed.update(absorb)
        kept.append(ThemeMerge(keep=merge.keep, absorb=absorb))
    return ThemeMerges(merges=kept)


_CONSOLIDATE = LLMTask(
    render=_render_consolidate, response_model=ThemeMerges, temperature=0.0, audit=_audit_merges
)


async def consolidate_theme_labels(llm: LLMClient, labels: list[tuple[str, int]]) -> ThemeMerges:
    """Which of the owner's labels are near-duplicates, keeping their own phrasing."""
    if len(labels) < 2:
        return ThemeMerges()
    logger.info("Consolidating focus pause themes labels=%d", len(labels))
    return await _CONSOLIDATE.run(llm, ThemeLabels(labels=tuple(labels)))
