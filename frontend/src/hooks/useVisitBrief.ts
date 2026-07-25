import { createVisitBrief, regenerateVisitBrief, updateVisitBrief } from "../api/health";
import type { VisitBrief, VisitBriefCreate, VisitBriefPatch } from "../types/health";

export function useVisitBrief() {
  return {
    create: (payload: VisitBriefCreate): Promise<VisitBrief> => createVisitBrief(payload),
    update: (id: string, patch: VisitBriefPatch): Promise<VisitBrief> => updateVisitBrief(id, patch),
    regenerate: (id: string): Promise<VisitBrief> => regenerateVisitBrief(id),
  };
}
