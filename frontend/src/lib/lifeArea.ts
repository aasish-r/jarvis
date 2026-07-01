import type { LifeArea } from "../types/api";

const LABELS: Record<LifeArea, string> = {
  work: "Work",
  personal: "Personal",
};

const CHIP_CLASSES: Record<LifeArea, string> = {
  work: "border-accent-gold-pale bg-accent-gold-pale text-accent-gold",
  personal: "border-[#d9e3d2] bg-[#eef3ea] text-[#5e7056]",
};

export function lifeAreaLabel(lifeArea: LifeArea): string {
  return LABELS[lifeArea];
}

export function lifeAreaChipClassName(lifeArea: LifeArea): string {
  return CHIP_CLASSES[lifeArea];
}
