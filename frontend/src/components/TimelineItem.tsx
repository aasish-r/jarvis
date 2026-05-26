import { useEffect, useRef } from "react";
import type { ProposedBlock } from "../types/api";

interface Props {
  block: ProposedBlock;
  index: number;
  status: "pending" | "accepted" | "rejected";
  taskTitle: string;
  onHover: (index: number | null) => void;
  isHighlighted: boolean;
}

export function TimelineItem({
  block,
  index,
  status,
  taskTitle,
  onHover,
  isHighlighted,
}: Props) {
  const itemRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (isHighlighted && itemRef.current) {
      itemRef.current.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }, [isHighlighted]);

  const dotColor =
    status === "accepted"
      ? "bg-[#22c55e]"
      : "bg-accent-gold";

  const isRejected = status === "rejected";

  return (
    <div
      ref={itemRef}
      data-block-id={index}
      className="relative flex gap-3 pb-3 transition-shadow duration-200"
      style={{
        boxShadow: isHighlighted
          ? "0 0 0 1px var(--color-accent-gold)"
          : "none",
        borderRadius: isHighlighted ? "6px" : undefined,
        opacity: isRejected ? 0.5 : 1,
      }}
      onMouseEnter={() => onHover(index)}
      onMouseLeave={() => onHover(null)}
    >
      {/* Dot + connector */}
      <div className="flex flex-col items-center shrink-0">
        <div className={`w-2 h-2 rounded-full ${dotColor} shrink-0 mt-1`} />
        <div className="w-[2px] flex-1 bg-accent-gold-pale mt-1" />
      </div>

      {/* Content */}
      <div className="min-w-0 flex-1 pr-1">
        <div
          className={`text-[11px] font-medium text-text-primary truncate ${isRejected ? "line-through" : ""}`}
        >
          {taskTitle}
        </div>
        <div className="text-[11px] font-normal text-text-dim">
          {block.starts_at} - {block.ends_at}
        </div>
        <div className="text-[11px] font-normal text-text-muted mt-1">
          {block.reasoning}
        </div>
      </div>
    </div>
  );
}
