import { useEffect, useMemo, useState } from "react";
import type { FinanceTransaction } from "../../types/finance";

interface Snapshot {
  tags: string;
  head: string;
  note: string;
}

function snapshotOf(row: FinanceTransaction): Snapshot {
  return {
    tags: (row.tags ?? []).join("\u0000"),
    head: row.head_id ?? "",
    note: row.note ?? "",
  };
}

/**
 * Rows Jarvis (or the drawer) changed since this page loaded, keyed by id:
 * "Tagged just now" when a Tag was added, else "Updated just now". The first
 * time a row is seen is its baseline, so a reload clears every mark, and an
 * Undo that puts the old values back clears it too.
 */
export function useJustChanged(
  rows: FinanceTransaction[],
): Map<string, string> {
  const [baseline, setBaseline] = useState<Map<string, Snapshot>>(
    () => new Map(),
  );

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- baseline of rows first seen
    setBaseline((prev) => {
      let next = prev;
      for (const row of rows) {
        if (prev.has(row.id)) continue;
        if (next === prev) next = new Map(prev);
        next.set(row.id, snapshotOf(row));
      }
      return next;
    });
  }, [rows]);

  return useMemo(() => {
    const changed = new Map<string, string>();
    for (const row of rows) {
      const before = baseline.get(row.id);
      if (!before) continue;
      const now = snapshotOf(row);
      if (
        now.tags === before.tags &&
        now.head === before.head &&
        now.note === before.note
      )
        continue;
      const added = (row.tags ?? []).some(
        (tag) => !before.tags.split("\u0000").includes(tag),
      );
      changed.set(row.id, added ? "Tagged just now" : "Updated just now");
    }
    return changed;
  }, [rows, baseline]);
}
