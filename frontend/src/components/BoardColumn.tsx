import type { ReactNode } from "react";
import type { BoardStatus } from "../types/api";

interface Props {
  status: BoardStatus;
  label: string;
  count: number;
  overdueCount?: number;
  children: ReactNode;
}

export function BoardColumn({
  status,
  label,
  count,
  overdueCount = 0,
  children,
}: Props) {
  const suffix = overdueCount > 0 ? ` (${overdueCount} overdue)` : "";

  return (
    <div
      data-column={status}
      className="flex flex-col w-[220px] shrink-0 bg-bg-rail border border-border-subtle rounded-lg p-2.5 max-h-[calc(100vh-220px)]"
    >
      <header className="flex justify-between items-baseline mb-2 px-1">
        <span className="text-[10px] uppercase tracking-wider text-text-muted font-medium">
          {label}
        </span>
        <span className="text-[10px] text-text-dim">
          {count}
          {suffix}
        </span>
      </header>

      <div className="flex-1 overflow-y-auto min-h-[40px]">
        {count === 0 ? (
          <p className="text-[11px] text-text-dim italic px-1 py-2">No tasks</p>
        ) : (
          children
        )}
      </div>
    </div>
  );
}
