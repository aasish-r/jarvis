import type { LifeArea } from "../types/api";

const LABELS: Record<LifeArea, string> = {
  work: "Work",
  personal: "Personal",
};

export function lifeAreaLabel(lifeArea: LifeArea): string {
  return LABELS[lifeArea];
}
