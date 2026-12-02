import { MEMORY_GROUP_SPECS } from "../types/memories";
import type { Memory, MemorySource } from "../types/memories";
import type { MemoryListViewGroup } from "../viewComponents/MemoryListView";

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** The `YYYY-MM-DD` and clock components of a user-local ISO datetime. */
function isoParts(
  iso: string,
): { year: number; month: number; day: number; time: string } | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso);
  if (!match) return null;
  return {
    year: Number(match[1]),
    month: Number(match[2]),
    day: Number(match[3]),
    time: `${match[4]}:${match[5]}`,
  };
}

/**
 * Stored timestamps are naive UTC; a derived `next_occurrence` carries its
 * offset. Read the former as an instant so the local calendar day is right.
 */
function parseStoredInstant(iso: string): Date {
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(iso);
  return new Date(hasZone ? iso : `${iso}Z`);
}

/**
 * "You told me · 12 Oct" / "Learned from your journal · 3 Oct" — the quiet
 * provenance line the Pane receives preformatted. `created_at` is stored UTC,
 * so the day is read from the user's local clock.
 */
export function formatMemoryProvenance(
  source: MemorySource,
  createdAt: string,
): string {
  const prefix =
    source === "journal_extracted"
      ? "Learned from your journal"
      : source === "finance_note"
        ? "From a purchase comment"
        : "You told me";
  const created = parseStoredInstant(createdAt);
  if (Number.isNaN(created.getTime())) return prefix;
  return `${prefix} · ${created.getDate()} ${MONTHS[created.getMonth()]}`;
}

/** "Tue 28 Oct, 10:00" — the next-occurrence display the Pane receives preformatted. */
function formatMemoryNext(nextOccurrence: string | null): string | null {
  if (!nextOccurrence) return null;
  const parts = isoParts(nextOccurrence);
  if (!parts) return null;
  const date = new Date(parts.year, parts.month - 1, parts.day, 12);
  return `${WEEKDAYS[date.getDay()]} ${parts.day} ${MONTHS[parts.month - 1]}, ${parts.time}`;
}

/**
 * Group active facts by domain (Everywhere first), dropping empty groups and
 * private facts: the `memory.list` payload built from the REST read. Settings
 * and the conversation Pane both build it here, so the two cannot drift.
 */
export function buildMemoryGroups(memories: Memory[]): MemoryListViewGroup[] {
  const active = memories.filter(
    (memory) => memory.status !== "forgotten" && memory.category !== "private",
  );
  const groups: MemoryListViewGroup[] = [];
  for (const spec of MEMORY_GROUP_SPECS) {
    const items = active
      .filter((memory) => memory.domain === spec.key)
      .map((memory) => ({
        id: memory.id,
        text: memory.text,
        category: memory.category,
        kind: memory.kind,
        provenance: formatMemoryProvenance(memory.source, memory.created_at),
        quote: memory.source_quote ?? null,
        next: formatMemoryNext(memory.next_occurrence),
      }));
    if (items.length === 0) continue;
    groups.push({
      key: spec.key,
      label: spec.label,
      used_when: spec.usedWhen,
      items,
    });
  }
  return groups;
}
