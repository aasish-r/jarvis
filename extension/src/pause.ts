// The pause (#557): decide whether a page pauses, and draw the card.
//
// `decidePause` is pure (no chrome.*, no DOM) so the rules are testable at the
// module boundary: a site pauses only while a focus window is running, only if
// it is a tracked site whose pause is on (never one marked work), and not
// while an earlier pause is still letting it open. Outside focus nothing
// pauses and nothing is asked.

import type { PauseContext, PauseReply, PauseWindow } from "./api";

export type PauseView = {
  title: string;
  /** Minutes to the block's end; null for a focus session, which has no end. */
  minutesLeft: number | null;
  change: string | null;
  shortcuts: string[];
  openMinutes: number;
  timeBlockId: string;
  /** The tracked domain the grace is keyed on (subdomains share it). */
  domainKey: string;
  siteLabel: string;
};

function matches(host: string, domain: string): boolean {
  const d = domain.toLowerCase();
  return host === d || host.endsWith(`.${d}`);
}

/** The window running at `nowMs`, preferring the one that started last. */
export function runningWindow(
  ctx: PauseContext,
  nowMs: number,
): PauseWindow | null {
  const all = [...ctx.windows];
  if (ctx.running) all.push(ctx.running);
  let best: PauseWindow | null = null;
  for (const w of all) {
    const start = Date.parse(w.starts_at);
    const end = Date.parse(w.ends_at);
    if (!(start <= nowMs && nowMs < end)) continue;
    if (!best || start > Date.parse(best.starts_at)) best = w;
  }
  return best;
}

export function decidePause(
  ctx: PauseContext | null,
  host: string,
  nowMs: number,
  openUntil: Record<string, number>,
): PauseView | null {
  if (!ctx) return null;
  const win = runningWindow(ctx, nowMs);
  if (!win) return null;

  // Most specific tracked site wins; no tracked site (or pause off / work) → no pause.
  let item: { domain: string; label: string; pauses: boolean } | null = null;
  for (const t of ctx.tracked) {
    if (t.kind !== "web" || !t.domain || !matches(host, t.domain)) continue;
    if (!item || t.domain.length > item.domain.length) {
      item = { domain: t.domain.toLowerCase(), label: t.label, pauses: t.pauses };
    }
  }
  if (!item || !item.pauses) return null;
  if ((openUntil[item.domain] ?? 0) > nowMs) return null;

  // A session's ends_at is only the server's refresh horizon, not an end.
  const minutesLeft =
    win.source === "session"
      ? null
      : Math.max(1, Math.ceil((Date.parse(win.ends_at) - nowMs) / 60000));
  return {
    title: win.title,
    minutesLeft,
    change: ctx.change,
    shortcuts: ctx.shortcuts.slice(0, 3),
    openMinutes: ctx.open_minutes,
    timeBlockId: win.time_block_id,
    domainKey: item.domain,
    siteLabel: item.label,
  };
}

// ─── the card ──────────────────────────────────────────────────────────────

export type PauseHandlers = {
  /** Records the answer; resolves with Jarvis's reply (null when none). */
  onAnswer(input: { answer?: string; shortcut?: string }): Promise<PauseReply | null>;
  /** "Skip and open": record and let the page through. */
  onSkip(): void;
  /** "Back to work" / "Back to it": record (if not yet) and close the tab. */
  onBack(answered: boolean): void;
  /** Open Jarvis's planner on the task, in a new tab. */
  onSplit(taskId: string): void;
  /** The card is gone, whichever way it closed. */
  onClosed(): void;
};

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  cls?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

/** Draws the pause in a shadow root so the host page can't style or read it. */
export function showPauseCard(
  view: PauseView,
  css: string,
  handlers: PauseHandlers,
): () => void {
  const host = el("div");
  host.id = "jarvis-pause-root";
  host.style.cssText =
    "all:initial;position:fixed;inset:0;z-index:2147483647;";
  const shadow = host.attachShadow({ mode: "closed" });
  const style = el("style");
  style.textContent = css;
  shadow.append(style);

  const scrim = el("div", "scrim");
  const card = el("div", "card");
  card.setAttribute("role", "dialog");
  card.setAttribute("aria-modal", "true");
  card.setAttribute("aria-label", "What pulled you here?");
  scrim.append(card);
  shadow.append(scrim);

  const prevOverflow = document.documentElement.style.overflow;
  document.documentElement.style.overflow = "hidden";
  document.documentElement.append(host);

  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    document.documentElement.style.overflow = prevOverflow;
    host.remove();
    handlers.onClosed();
  };

  const header = (): void => {
    card.append(
      el(
        "p",
        "eyebrow",
        view.minutesLeft === null ? "In focus" : `In focus · ${view.minutesLeft} min left`,
      ),
    );
    card.append(el("h2", "block", view.title));
    if (view.change) card.append(el("p", "change", `This week's change: ${view.change}`));
  };

  const drawAsk = (): void => {
    card.replaceChildren();
    header();
    card.append(el("p", "question", "What pulled you here?"));
    const field = el("textarea", "field");
    field.rows = 2;
    field.maxLength = 500;
    field.placeholder = "In a few words…";
    card.append(field);

    const send = (input: { answer?: string; shortcut?: string }): void => {
      drawThinking();
      handlers
        .onAnswer(input)
        .catch(() => null)
        .then((reply) => drawReply(reply));
    };

    if (view.shortcuts.length > 0) {
      const row = el("div", "chips");
      for (const label of view.shortcuts) {
        const chip = el("button", "chip", label);
        chip.type = "button";
        chip.addEventListener("click", () => send({ shortcut: label }));
        row.append(chip);
      }
      card.append(row);
    }

    const actions = el("div", "actions");
    const answer = el("button", "primary", "Answer");
    answer.type = "button";
    const submit = (): void => {
      const text = field.value.trim();
      if (text) send({ answer: text });
    };
    answer.addEventListener("click", submit);
    field.addEventListener("keydown", (e) => {
      e.stopPropagation();
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        submit();
      }
    });
    // Keep the host page's shortcuts from firing while the owner types.
    field.addEventListener("keyup", (e) => e.stopPropagation());
    field.addEventListener("keypress", (e) => e.stopPropagation());

    const back = el("button", "secondary", "Back to work");
    back.type = "button";
    back.addEventListener("click", () => {
      close();
      handlers.onBack(false);
    });
    actions.append(answer, back);
    card.append(actions);

    const skip = el("button", "link", "Skip and open");
    skip.type = "button";
    skip.addEventListener("click", () => {
      close();
      handlers.onSkip();
    });
    card.append(skip);
    queueMicrotask(() => field.focus());
  };

  const drawThinking = (): void => {
    card.replaceChildren();
    header();
    card.append(el("p", "thinking", "Thinking of one next step…"));
  };

  const drawReply = (reply: PauseReply | null): void => {
    if (closed) return;
    card.replaceChildren();
    header();
    if (reply) {
      card.append(el("p", "reply-headline", reply.headline));
      if (reply.body) card.append(el("p", "reply-body", reply.body));
    } else {
      card.append(el("p", "reply-headline", "Noted — thanks for saying."));
    }
    const actions = el("div", "actions");
    const backIt = el("button", "primary", "Back to it");
    backIt.type = "button";
    backIt.addEventListener("click", () => {
      close();
      handlers.onBack(true);
    });
    actions.append(backIt);
    const action = reply?.action;
    if (action && action.kind === "split_task") {
      const split = el("button", "secondary", `Split '${action.task_title}' into steps`);
      split.type = "button";
      split.addEventListener("click", () => handlers.onSplit(action.task_id));
      actions.append(split);
    }
    card.append(actions);
    const open = el("button", "link", `Open ${view.siteLabel} for ${view.openMinutes} min`);
    open.type = "button";
    open.addEventListener("click", close);
    card.append(open);
  };

  drawAsk();
  return close;
}
