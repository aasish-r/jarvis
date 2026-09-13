// PROTOTYPE — throwaway. Answers: "what should the chat-first shell look like?"
// Three structurally different variants switchable via ?variant=A|B|C.
// Real design-system primitives, mock data, simulated assistant. No backend.
// Delete this file (and its route in App.tsx) once a direction is chosen.
import { useEffect, useMemo, useState, type ReactElement } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Button,
  Card,
  Chip,
  Divider,
  Heading,
  IconButton,
  LifeAreaChip,
  ProgressBar,
  SectionLabel,
  Text,
} from "../ui";

/* ------------------------------------------------------------------ */
/* Mock data                                                          */
/* ------------------------------------------------------------------ */

const GOALS = [
  { title: "Kitchen remodel", progress: 62, area: "personal" as const },
  { title: "Run a half marathon", progress: 38, area: "personal" as const },
  { title: "Ship Jarvis v1", progress: 74, area: "work" as const },
];

const TASKS = [
  { title: "Measure countertops", done: true },
  { title: "Call tiler about Saturday", done: false },
  { title: "Order cabinet handles", done: false },
  { title: "Draft week plan", done: false },
];

const PLAN = [
  { time: "07:00", label: "Morning run", kind: "personal" },
  { time: "09:00", label: "Deep work — agent loop", kind: "work" },
  { time: "13:00", label: "Call tiler", kind: "personal" },
  { time: "15:00", label: "Ship v1 checklist", kind: "work" },
];

const WEIGHT = [82, 81.6, 81.8, 81.2, 80.9, 81.1, 80.6, 80.4];

/* ------------------------------------------------------------------ */
/* View Components                                                    */
/* ------------------------------------------------------------------ */

function GoalList() {
  return (
    <Card padding="lg" className="space-y-4">
      <div className="flex items-center justify-between">
        <SectionLabel>Goals</SectionLabel>
        <Text variant="micro">3 active</Text>
      </div>
      <div className="space-y-3">
        {GOALS.map((g) => (
          <div key={g.title} className="space-y-1.5">
            <div className="flex items-center justify-between gap-3">
              <Text variant="body-strong">{g.title}</Text>
              <LifeAreaChip lifeArea={g.area} />
            </div>
            <div className="flex items-center gap-3">
              <ProgressBar value={g.progress} />
              <Text variant="micro" className="w-8 text-right">
                {g.progress}%
              </Text>
            </div>
          </div>
        ))}
      </div>
    </Card>
  );
}

function GoalProgress() {
  return (
    <Card padding="lg" className="space-y-4">
      <div className="flex items-baseline justify-between">
        <Heading variant="rail">Kitchen remodel</Heading>
        <Chip variant="gold">62%</Chip>
      </div>
      <ProgressBar value={62} />
      <div className="grid grid-cols-7 gap-1">
        {["M", "T", "W", "T", "F", "S", "S"].map((d, i) => (
          <div key={i} className="space-y-1 text-center">
            <div
              className={
                i < 5
                  ? "h-8 rounded-sm bg-accent-gold-pale"
                  : "h-8 rounded-sm bg-bg-chip"
              }
            />
            <Text variant="micro">{d}</Text>
          </div>
        ))}
      </div>
      <Text variant="muted">
        On track. Two tiling sessions this week kept you ahead of your weekly
        target.
      </Text>
    </Card>
  );
}

function JournalEntry() {
  return (
    <Card variant="ai" padding="lg" className="space-y-3">
      <SectionLabel>Journal · today</SectionLabel>
      <Text variant="prose">
        Felt great after the run — legs finally feel like they belong to me
        again. The kitchen is slower than I want, but the tiler is booked and
        that's the hard part done.
      </Text>
    </Card>
  );
}

function DayPlan() {
  return (
    <Card padding="none">
      <div className="flex items-center justify-between px-5 pt-5">
        <Heading variant="rail">Tomorrow</Heading>
        <Text variant="micro">4 blocks</Text>
      </div>
      <div className="mt-3 divide-y divide-border-subtle">
        {PLAN.map((p) => (
          <div key={p.time} className="flex items-center gap-4 px-5 py-3">
            <Text variant="micro" className="w-10">
              {p.time}
            </Text>
            <div
              className={
                p.kind === "work"
                  ? "h-8 w-1 rounded-pill bg-accent-gold"
                  : "h-8 w-1 rounded-pill bg-life-personal-text"
              }
            />
            <Text variant="body" className="flex-1">
              {p.label}
            </Text>
            <Chip variant="outline">{p.kind}</Chip>
          </div>
        ))}
      </div>
    </Card>
  );
}

function TaskList() {
  return (
    <Card padding="lg" className="space-y-3">
      <SectionLabel>Pending tasks</SectionLabel>
      <div className="space-y-2">
        {TASKS.map((t) => (
          <label key={t.title} className="flex items-center gap-3">
            <span
              className={
                t.done
                  ? "flex h-4 w-4 items-center justify-center rounded-sm bg-accent-gold text-micro text-text-oncard-dark"
                  : "h-4 w-4 rounded-sm border border-border-default"
              }
            >
              {t.done ? "✓" : ""}
            </span>
            <Text
              variant={t.done ? "muted" : "body"}
              className={t.done ? "line-through" : ""}
            >
              {t.title}
            </Text>
          </label>
        ))}
      </div>
    </Card>
  );
}

function WeightTrend() {
  const max = Math.max(...WEIGHT);
  const min = Math.min(...WEIGHT);
  const points = WEIGHT.map(
    (w, i) =>
      `${(i / (WEIGHT.length - 1)) * 100},${
        30 - ((w - min) / (max - min || 1)) * 28
      }`,
  ).join(" ");
  return (
    <Card padding="lg" className="space-y-3">
      <div className="flex items-baseline justify-between">
        <SectionLabel>Weight · 8 weeks</SectionLabel>
        <Text variant="micro">−1.6 kg</Text>
      </div>
      <svg viewBox="0 0 100 30" className="h-16 w-full" preserveAspectRatio="none">
        <polyline
          points={points}
          fill="none"
          stroke="var(--color-accent-gold)"
          strokeWidth="1.5"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
    </Card>
  );
}

function IdleWidget({
  label,
  value,
  detail,
}: {
  label: string;
  value: string;
  detail: string;
}) {
  return (
    <Card padding="md" className="space-y-1">
      <SectionLabel>{label}</SectionLabel>
      <Heading variant="rail">{value}</Heading>
      <Text variant="muted">{detail}</Text>
    </Card>
  );
}

function SessionResolution() {
  const [outcome, setOutcome] = useState<"done" | "missed" | null>(null);
  const [rating, setRating] = useState(0);
  const [note, setNote] = useState("");
  const reasons = ["Tired", "Interrupted", "Avoiding", "Unclear", "Something else"];
  return (
    <Card padding="lg" className="space-y-5">
      <div className="space-y-1">
        <SectionLabel>Post-session check-in</SectionLabel>
        <Heading variant="rail">Deep work — agent loop</Heading>
        <Text variant="muted">14:00 – 15:30 · deep work · work</Text>
      </div>

      <div className="space-y-2">
        <Text variant="label">How did it go?</Text>
        <div className="flex gap-2">
          <Button
            variant={outcome === "done" ? "primary" : "ghost"}
            size="sm"
            onClick={() => setOutcome("done")}
          >
            Done
          </Button>
          <Button
            variant={outcome === "missed" ? "primary" : "ghost"}
            size="sm"
            onClick={() => setOutcome("missed")}
          >
            Missed
          </Button>
        </div>
      </div>

      {outcome === "missed" && (
        <div className="space-y-2">
          <Text variant="label">What got in the way?</Text>
          <div className="flex flex-wrap gap-1.5">
            {reasons.map((r) => (
              <button key={r} className="hover:opacity-70">
                <Chip variant="outline" shape="rail">
                  {r}
                </Chip>
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="space-y-2">
        <Text variant="label">Focus quality</Text>
        <div className="flex gap-1.5">
          {[1, 2, 3, 4, 5].map((n) => (
            <button
              key={n}
              onClick={() => setRating(n)}
              className={
                n <= rating
                  ? "h-7 w-7 rounded-full bg-accent-gold text-micro text-text-oncard-dark"
                  : "h-7 w-7 rounded-full border border-border-default text-micro text-text-dim hover:border-border-focus"
              }
            >
              {n}
            </button>
          ))}
        </div>
      </div>

      <div className="space-y-2">
        <Text variant="label">Reflection (optional)</Text>
        <textarea
          value={note}
          onChange={(e) => setNote(e.target.value)}
          rows={2}
          placeholder="What helped, what didn't…"
          className="w-full resize-none rounded-md border border-border-default bg-bg-edit px-3 py-2 text-sm text-text-primary outline-none focus:border-border-focus"
        />
      </div>

      <div className="flex items-center gap-2">
        <Button size="sm" disabled={!outcome}>
          Save check-in
        </Button>
        <Button variant="ghost" size="sm">
          Skip
        </Button>
      </div>
    </Card>
  );
}

const VIEWS: Record<string, () => ReactElement> = {
  "planner.sessionResolution": SessionResolution,
  "goals.list": GoalList,
  "goals.progress": GoalProgress,
  "journal.entry": JournalEntry,
  "planner.dayPlan": DayPlan,
  "tasks.list": TaskList,
  "metrics.weight": WeightTrend,
  "widget.yesterday": () => (
    <IdleWidget label="Yesterday" value="2 blocks done" detail="You kept the morning run." />
  ),
  "widget.loops": () => (
    <IdleWidget label="Open loops" value="3 waiting" detail="Tiler, handles, invoice." />
  ),
  "widget.momentum": () => (
    <IdleWidget label="Momentum" value="5-day streak" detail="Journal + movement." />
  ),
};

const IDLE_FOCUS = ["widget.yesterday", "widget.loops", "widget.momentum"];

function renderView(id: string) {
  const View = VIEWS[id];
  if (!View) return null;
  return <View key={id} />;
}

/* ------------------------------------------------------------------ */
/* Simulated assistant                                                */
/* ------------------------------------------------------------------ */

type Msg = { id: number; role: "user" | "assistant"; content: string; refs?: string[] };

type FocusResponse = { text: string; focus: string[]; workspace?: string };

function respondTo(prompt: string): FocusResponse {
  const p = prompt.toLowerCase();
  if (p.includes("planner") || p.includes("board"))
    return {
      text: "Opening your planner. I've kept the thread here if you need me.",
      focus: [],
      workspace: "planner",
    };
  if (p.includes("session") || p.includes("check-in") || p.includes("checkin"))
    return {
      text: "Let's close it out. How did the session go?",
      focus: ["planner.sessionResolution"],
    };
  if (p.includes("journal"))
    return {
      text: "Added that to your journal for today.",
      focus: ["journal.entry"],
    };
  if (p.includes("schedule") || p.includes("tomorrow") || p.includes("plan my day"))
    return {
      text: "Here's a first pass at tomorrow. Tell me what to move.",
      focus: ["planner.dayPlan", "tasks.list"],
    };
  if (p.includes("doing") || p.includes("remodel") || p.includes("progress"))
    return {
      text: "Here's where the kitchen remodel stands.",
      focus: ["goals.progress", "metrics.weight"],
    };
  if (p.includes("task"))
    return { text: "Here are your pending tasks.", focus: ["tasks.list"] };
  if (p.includes("goal"))
    return {
      text: "Here are your goals, with how this week is going.",
      focus: ["goals.list", "goals.progress"],
    };
  return {
    text: "I've pulled together what looks relevant. Ask me to go deeper on any of it.",
    focus: ["goals.list", "metrics.weight"],
  };
}

function useSim() {
  const [messages, setMessages] = useState<Msg[]>([
    {
      id: 0,
      role: "assistant",
      content: "Morning. What can I help you with?",
    },
  ]);
  const [focus, setFocus] = useState<string[]>([]);
  const [workspace, setWorkspace] = useState<string | null>(null);
  const [collapsed, setCollapsed] = useState(false);
  const nextId = useMemo(() => ({ v: 1 }), []);

  function send(prompt: string) {
    const trimmed = prompt.trim();
    if (!trimmed) return;
    const r = respondTo(trimmed);
    setMessages((m) => [
      ...m,
      { id: nextId.v++, role: "user", content: trimmed },
      {
        id: nextId.v++,
        role: "assistant",
        content: r.text,
        refs: r.focus.length ? r.focus : undefined,
      },
    ]);
    setFocus(r.focus);
    if (r.workspace) {
      setWorkspace(r.workspace);
      setCollapsed(true);
    } else {
      setWorkspace(null);
      setCollapsed(false);
    }
  }

  function startCheckin() {
    setMessages((m) => [
      ...m,
      {
        id: nextId.v++,
        role: "user",
        content: "Log how my 2pm deep-work block went",
      },
      {
        id: nextId.v++,
        role: "assistant",
        content: "Let's close it out. How did the session go?",
        refs: ["planner.sessionResolution"],
      },
    ]);
    setFocus(["planner.sessionResolution"]);
    setWorkspace(null);
    setCollapsed(false);
  }

  function recall(ids: string[]) {
    setFocus(ids);
    setWorkspace(null);
    setCollapsed(false);
  }

  const pending = focus.length === 0 && !workspace;
  return {
    messages,
    focus: pending ? IDLE_FOCUS : focus,
    workspace,
    collapsed,
    setCollapsed,
    send,
    startCheckin,
    recall,
  };
}

type Sim = ReturnType<typeof useSim>;

/* ------------------------------------------------------------------ */
/* Shared pieces                                                      */
/* ------------------------------------------------------------------ */

function Transcript({
  sim,
  compact = false,
}: {
  sim: Sim;
  compact?: boolean;
}) {
  return (
    <div className={`space-y-4 ${compact ? "pr-1" : ""}`}>
      {sim.messages.map((m) => (
        <div
          key={m.id}
          className={`flex flex-col ${
            m.role === "user" ? "items-end" : "items-start"
          }`}
        >
          <div
            className={`whitespace-pre-wrap rounded-lg px-3.5 py-2 text-sm ${
              m.role === "user"
                ? "max-w-[85%] bg-bg-button-primary text-text-oncard-dark"
                : "border border-border-subtle bg-bg-card text-text-primary"
            }`}
          >
            {m.content}
          </div>
        </div>
      ))}
    </div>
  );
}

function Composer({
  sim,
  autoFocus = false,
}: {
  sim: Sim;
  autoFocus?: boolean;
}) {
  const [draft, setDraft] = useState("");
  function submit() {
    sim.send(draft);
    setDraft("");
  }
  return (
    <div className="flex items-end gap-2">
      <textarea
        autoFocus={autoFocus}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            submit();
          }
        }}
        rows={1}
        placeholder="Message Jarvis…"
        className="flex-1 resize-none rounded-md border border-border-default bg-bg-card px-3 py-2 text-sm text-text-primary outline-none focus:border-border-focus"
      />
      <Button onClick={submit} disabled={!draft.trim()}>
        Send
      </Button>
    </div>
  );
}

const QUICK = [
  "Show me my goals",
  "How is the remodel doing?",
  "Add to my journal: felt great after the run",
  "Help me schedule tomorrow",
  "Log my 2pm session",
  "Open my planner",
];

function QuickPrompts({ sim }: { sim: Sim }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {QUICK.map((q) => (
        <button key={q} onClick={() => sim.send(q)} className="hover:opacity-70">
          <Chip variant="neutral" shape="rail">
            {q}
          </Chip>
        </button>
      ))}
    </div>
  );
}

function PaneHeader({ title }: { title: string }) {
  return (
    <div className="space-y-0.5">
      <Text variant="micro">Side Panel</Text>
      <Heading variant="section">{title}</Heading>
    </div>
  );
}

function PaneCardStack({ sim }: { sim: Sim }) {
  return (
    <div className="space-y-4">
      {sim.focus.map((id) => renderView(id))}
    </div>
  );
}

function PlannerWorkspace() {
  const rows = [
    "06:00",
    "07:00",
    "08:00",
    "09:00",
    "10:00",
    "11:00",
    "12:00",
    "13:00",
    "14:00",
    "15:00",
  ];
  const filled: Record<string, string> = {
    "07:00": "Morning run",
    "09:00": "Deep work — agent loop",
    "13:00": "Call tiler",
    "15:00": "Ship v1 checklist",
  };
  return (
    <Card padding="none" className="h-full overflow-hidden">
      <div className="flex items-center justify-between border-b border-border-subtle px-5 py-4">
        <div className="space-y-0.5">
          <Text variant="micro">Workspace</Text>
          <Heading variant="hero">Planner</Heading>
        </div>
        <Chip variant="gold">Tomorrow</Chip>
      </div>
      <div className="h-[calc(100%-73px)] divide-y divide-border-subtle overflow-y-auto">
        {rows.map((r) => (
          <div key={r} className="flex min-h-14 items-center gap-4 px-5 py-2">
            <Text variant="micro" className="w-10">
              {r}
            </Text>
            <div className="flex-1">
              {filled[r] ? (
                <div className="rounded-md border border-border-default bg-bg-edit px-3 py-2 text-sm text-text-primary">
                  {filled[r]}
                </div>
              ) : (
                <div className="h-8 rounded-md border border-dashed border-border-subtle" />
              )}
            </div>
          </div>
        ))}
      </div>
    </Card>
  );
}

function FocusGrid({ sim, cols = 1 }: { sim: Sim; cols?: 1 | 2 | 3 }) {
  const cls =
    cols === 3
      ? "grid grid-cols-1 gap-4 xl:grid-cols-3"
      : cols === 2
        ? "grid grid-cols-1 gap-4 xl:grid-cols-2"
        : "space-y-4";
  return (
    <div className={cls}>
      {sim.focus.map((id) => renderView(id))}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Variant A — Two Zones (fixed split)                                */
/* ------------------------------------------------------------------ */

function VariantA({ sim }: { sim: Sim }) {
  if (sim.collapsed) {
    return <VariantARailPanel sim={sim} />;
  }
  return (
    <div className="flex min-h-0 flex-1">
      <section className="flex w-[440px] shrink-0 flex-col border-r border-border-default bg-bg-rail">
        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-6">
          <Text variant="micro">Conversation</Text>
          <Transcript sim={sim} />
        </div>
        <div className="space-y-3 border-t border-border-subtle px-5 py-4">
          <QuickPrompts sim={sim} />
          <Composer sim={sim} />
        </div>
      </section>
      <section className="flex flex-1 flex-col gap-4 overflow-y-auto bg-bg-page px-8 py-6">
        <div className="flex items-center justify-between">
          <PaneHeader title={sim.workspace ? sim.workspace : "For you"} />
          <div className="flex items-center gap-2">
            {sim.workspace ? (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => sim.recall(sim.focus)}
              >
                Back to pane
              </Button>
            ) : null}
            {sim.workspace ? (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => sim.setCollapsed(true)}
              >
                Collapse conversation →
              </Button>
            ) : null}
          </div>
        </div>
        {sim.workspace === "planner" ? (
          <div className="min-h-0 flex-1">
            <PlannerWorkspace />
          </div>
        ) : (
          <PaneCardStack sim={sim} />
        )}
      </section>
    </div>
  );
}

function VariantARailPanel({ sim }: { sim: Sim }) {
  return (
    <div className="flex min-h-0 flex-1">
      <section className="flex w-14 shrink-0 flex-col items-center gap-3 border-r border-border-default bg-bg-rail py-6">
        <span className="font-serif text-lg text-accent-gold">J</span>
        <button
          onClick={() => sim.setCollapsed(false)}
          className="text-text-dim hover:text-text-primary"
          title="Expand conversation"
        >
          »
        </button>
      </section>
      <section className="flex flex-1 flex-col overflow-hidden bg-bg-page px-8 py-6">
        <div className="mb-4 flex items-center justify-between">
          <PaneHeader title="Planner" />
          <Button variant="ghost" size="sm" onClick={() => sim.setCollapsed(false)}>
            Show conversation
          </Button>
        </div>
        <div className="min-h-0 flex-1">
          <PlannerWorkspace />
        </div>
      </section>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Variant B — Command Rail + Stage                                   */
/* ------------------------------------------------------------------ */

function VariantB({ sim }: { sim: Sim }) {
  const idle = sim.focus.every((f) => f.startsWith("widget."));
  return (
    <div className="flex min-h-0 flex-1">
      <section className="flex w-[320px] shrink-0 flex-col border-r border-border-default bg-bg-card">
        <div className="border-b border-border-subtle px-5 py-4">
          <Heading variant="section">Jarvis</Heading>
          <Text variant="muted">Your command rail</Text>
        </div>
        <div className="flex-1 space-y-3 overflow-y-auto px-5 py-4">
          <Transcript sim={sim} compact />
        </div>
        <div className="space-y-2 border-t border-border-subtle px-4 py-3">
          <Composer sim={sim} />
        </div>
      </section>
      <section className="flex flex-1 flex-col overflow-y-auto bg-bg-page px-10 py-8">
        <div className="mb-6 flex items-end justify-between">
          <div className="space-y-1">
            <Text variant="micro">Stage</Text>
            <Heading variant="display">
              {sim.workspace === "planner" ? "Planner" : idle ? "For you" : "In focus"}
            </Heading>
          </div>
          <QuickPrompts sim={sim} />
        </div>
        {sim.workspace === "planner" ? (
          <div className="min-h-0 flex-1">
            <PlannerWorkspace />
          </div>
        ) : (
          <FocusGrid sim={sim} cols={idle ? 3 : 2} />
        )}
      </section>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Variant C — Ambient Canvas (transform on first ask)                */
/* ------------------------------------------------------------------ */

function VariantC({ sim }: { sim: Sim }) {
  const idle =
    sim.messages.length <= 1 && sim.focus.every((f) => f.startsWith("widget."));
  if (idle) {
    return (
      <div className="flex min-h-0 flex-1 flex-col items-center justify-center bg-bg-page px-6">
        <div className="w-full max-w-[560px] space-y-6 text-center">
          <Heading variant="display">What shall we look at?</Heading>
          <Text variant="prose">
            Ask about your goals, health, or plan — Jarvis pulls what's relevant
            into view.
          </Text>
          <Composer sim={sim} autoFocus />
          <div className="flex flex-wrap justify-center gap-1.5">
            <QuickPrompts sim={sim} />
          </div>
        </div>
      </div>
    );
  }
  const canvas = (
    <section className="flex flex-1 flex-col overflow-y-auto bg-bg-page px-10 py-8">
      <div className="flex items-center justify-between">
        <PaneHeader title={sim.workspace ? "Planner" : "Canvas"} />
        <div className="flex items-center gap-2">
          {sim.workspace ? (
            <Button variant="ghost" size="sm" onClick={() => sim.recall(sim.focus)}>
              Back to pane
            </Button>
          ) : null}
          {sim.collapsed ? (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => sim.setCollapsed(false)}
            >
              Show conversation
            </Button>
          ) : null}
        </div>
      </div>
      <Divider className="my-5" />
      {sim.workspace === "planner" ? (
        <div className="min-h-0 flex-1">
          <PlannerWorkspace />
        </div>
      ) : (
        <PaneCardStack sim={sim} />
      )}
    </section>
  );

  if (sim.collapsed) {
    return (
      <div className="flex min-h-0 flex-1">
        <section className="flex w-14 shrink-0 flex-col items-center gap-4 border-r border-border-default bg-bg-rail py-6">
          <span className="font-serif text-lg text-accent-gold">J</span>
          <IconButton
            label="Expand conversation"
            onClick={() => sim.setCollapsed(false)}
          >
            »
          </IconButton>
          <button
            onClick={() => sim.setCollapsed(false)}
            className="mt-auto mb-2 flex h-9 w-9 items-center justify-center rounded-pill bg-bg-button-primary text-text-oncard-dark"
            title="Ask Jarvis"
          >
            ✎
          </button>
        </section>
        {canvas}
      </div>
    );
  }

  return (
    <div className="flex min-h-0 flex-1">
      <section className="flex w-[360px] shrink-0 flex-col border-r border-border-default bg-bg-card">
        <div className="flex items-center justify-between border-b border-border-subtle px-5 py-3">
          <Heading variant="section">Jarvis</Heading>
          <IconButton
            label="Collapse conversation"
            onClick={() => sim.setCollapsed(true)}
          >
            «
          </IconButton>
        </div>
        <div className="flex-1 space-y-3 overflow-y-auto px-5 py-5">
          <Transcript sim={sim} compact />
        </div>
        <div className="border-t border-border-subtle px-5 py-4">
          <Composer sim={sim} />
        </div>
      </section>
      {canvas}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Switcher + page                                                    */
/* ------------------------------------------------------------------ */

const VARIANT_NAMES: Record<string, string> = {
  A: "Two Zones",
  B: "Command Rail + Stage",
  C: "Ambient Canvas",
};
const ORDER = ["A", "B", "C"];

function PrototypeSwitcher({
  current,
  onChange,
}: {
  current: string;
  onChange: (v: string) => void;
}) {
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const t = e.target as HTMLElement;
      if (
        t &&
        (t.tagName === "INPUT" ||
          t.tagName === "TEXTAREA" ||
          t.isContentEditable)
      )
        return;
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        const i = ORDER.indexOf(current);
        const next =
          e.key === "ArrowRight"
            ? (i + 1) % ORDER.length
            : (i - 1 + ORDER.length) % ORDER.length;
        onChange(ORDER[next]);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [current, onChange]);

  const i = ORDER.indexOf(current);
  return (
    <div className="fixed bottom-6 left-1/2 z-50 flex -translate-x-1/2 items-center gap-3 rounded-pill border border-border-default bg-bg-button-primary px-3 py-2 text-text-oncard-dark shadow-floating">
      <IconButton
        label="Previous variant"
        onClick={() => onChange(ORDER[(i - 1 + ORDER.length) % ORDER.length])}
        className="text-text-oncard-dark hover:bg-bg-button-primary-hover"
      >
        ←
      </IconButton>
      <Text variant="micro" className="text-text-oncard-dark">
        {current} · {VARIANT_NAMES[current]}
      </Text>
      <IconButton
        label="Next variant"
        onClick={() => onChange(ORDER[(i + 1) % ORDER.length])}
        className="text-text-oncard-dark hover:bg-bg-button-primary-hover"
      >
        →
      </IconButton>
    </div>
  );
}

function FakeTopNav({ sim }: { sim: Sim }) {
  const [bellOpen, setBellOpen] = useState(false);
  const groups = [
    { label: "Reflect", items: ["Journal", "Learnings"] },
    { label: "Health", items: ["Physical", "Mental", "Whole"] },
    { label: "Planner", items: ["Tasks", "Calendar", "Goals", "Progress"] },
  ];
  return (
    <header className="relative flex items-center gap-6 border-b border-border-default bg-bg-page px-6 py-3">
      <span className="font-serif text-lg text-text-primary">Jarvis</span>
      <nav className="flex flex-1 items-center gap-5">
        {groups.map((g) => (
          <div key={g.label} className="flex items-center gap-3">
            <Text variant="micro">{g.label}</Text>
            {g.items.map((it) => (
              <span
                key={it}
                className="cursor-pointer text-sm text-text-secondary hover:text-text-primary"
              >
                {it}
              </span>
            ))}
          </div>
        ))}
      </nav>
      <div className="flex items-center gap-3">
        <div className="relative">
          <button
            onClick={() => setBellOpen((o) => !o)}
            aria-label="Notifications"
            className="relative text-text-muted hover:text-text-primary"
          >
            <svg
              className="h-4 w-4"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth={1.6}
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M14.857 17.082a23.848 23.848 0 0 0 5.454-1.31A8.967 8.967 0 0 1 18 9.75V9A6 6 0 0 0 6 9v.75a8.967 8.967 0 0 1-2.312 6.022c1.733.64 3.56 1.085 5.455 1.31m5.714 0a24.255 24.255 0 0 1-5.714 0m5.714 0a3 3 0 1 1-5.714 0"
              />
            </svg>
            <span className="absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full bg-accent-gold" />
          </button>
          {bellOpen && (
            <div className="absolute right-0 top-8 z-50 w-72 space-y-3 rounded-lg border border-border-default bg-bg-card p-4 shadow-floating">
              <div className="flex items-center justify-between">
                <SectionLabel>Notification</SectionLabel>
                <Text variant="micro">Just now</Text>
              </div>
              <div className="space-y-1">
                <Text variant="body-strong" as="div">
                  Session finished
                </Text>
                <Text variant="muted" as="div">
                  How did your 2pm deep-work block go?
                </Text>
              </div>
              <Button
                size="sm"
                onClick={() => {
                  setBellOpen(false);
                  sim.startCheckin();
                }}
              >
                Log it
              </Button>
            </div>
          )}
        </div>
        <Text variant="muted">Aarav</Text>
      </div>
    </header>
  );
}

export function PrototypeShell() {
  const [params, setParams] = useSearchParams();
  const variant = params.get("variant") ?? "A";
  const sim = useSim();

  function change(v: string) {
    const next = new URLSearchParams(params);
    next.set("variant", v);
    setParams(next, { replace: true });
  }

  return (
    <div className="flex h-screen flex-col bg-bg-page">
      <FakeTopNav sim={sim} />
      <div className="flex min-h-0 flex-1">
        {variant === "B" ? (
          <VariantB sim={sim} />
        ) : variant === "C" ? (
          <VariantC sim={sim} />
        ) : (
          <VariantA sim={sim} />
        )}
      </div>
      <PrototypeSwitcher current={variant} onChange={change} />
    </div>
  );
}
