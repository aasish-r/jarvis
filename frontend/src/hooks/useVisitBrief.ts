import { createVisitBrief, regenerateVisitBrief, updateVisitBrief } from "../api/health";
import { useHealthProfile } from "../contexts/HealthProfileContext";
import type { VisitBrief, VisitBriefCreate, VisitBriefPatch } from "../types/health";

export function useVisitBrief() {
  const { profile, role } = useHealthProfile();
  const profileUserId = role === "owner" ? undefined : profile?.user_id;
  return {
    create: (payload: VisitBriefCreate): Promise<VisitBrief> => profileUserId ? createVisitBrief(payload, profileUserId) : createVisitBrief(payload),
    update: (id: string, patch: VisitBriefPatch): Promise<VisitBrief> => profileUserId ? updateVisitBrief(id, patch, profileUserId) : updateVisitBrief(id, patch),
    regenerate: (id: string): Promise<VisitBrief> => profileUserId ? regenerateVisitBrief(id, profileUserId) : regenerateVisitBrief(id),
  };
}
