import type {
  VisitBrief,
  VisitBriefCreate,
  VisitBriefPatch,
} from "../types/health";
import { useHealthApi } from "./useHealthApi";

export function useVisitBrief() {
  const api = useHealthApi();
  return {
    create: (payload: VisitBriefCreate): Promise<VisitBrief> =>
      api.createVisitBrief(payload),
    update: (id: string, patch: VisitBriefPatch): Promise<VisitBrief> =>
      api.updateVisitBrief(id, patch),
    regenerate: (id: string): Promise<VisitBrief> =>
      api.regenerateVisitBrief(id),
  };
}
