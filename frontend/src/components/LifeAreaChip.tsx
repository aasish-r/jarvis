import type { LifeArea } from "../types/api";
import { lifeAreaChipClassName, lifeAreaLabel } from "../lib/lifeArea";

interface Props {
  lifeArea: LifeArea;
  className?: string;
}

export function LifeAreaChip({ lifeArea, className = "" }: Props) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-1.5 py-0.5 text-[9px] font-medium uppercase tracking-wide ${lifeAreaChipClassName(lifeArea)} ${className}`}
    >
      {lifeAreaLabel(lifeArea)}
    </span>
  );
}
