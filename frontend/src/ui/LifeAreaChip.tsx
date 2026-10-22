import type { LifeArea } from "../types/api";
import { lifeAreaLabel } from "../lib/lifeArea";
import { Chip } from "./Chip";
import { cn } from "./cn";

export type { LifeArea };

const CLASSES: Record<LifeArea, string> = {
  work: "border border-life-work-border bg-life-work-bg text-life-work-text",
  personal:
    "border border-life-personal-border bg-life-personal-bg text-life-personal-text",
};

interface Props {
  lifeArea: LifeArea;
  className?: string;
}

export function LifeAreaChip({ lifeArea, className }: Props) {
  return (
    <Chip
      variant="plain"
      size="sm"
      micro
      className={cn(CLASSES[lifeArea], className)}
    >
      {lifeAreaLabel(lifeArea)}
    </Chip>
  );
}
