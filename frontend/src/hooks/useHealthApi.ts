import { useMemo } from "react";
import { createHealthApi, type HealthApi } from "../api/health";
import { useHealthProfile } from "../contexts/HealthProfileContext";

// The single seam for health profile scoping: reads the selected profile from
// context and returns health calls already bound to it. `profileUserId` on the
// returned api is the scoped id (undefined for the owner's own record), so call
// sites never re-derive `role === "owner" ? undefined : profile?.user_id`.
export function useHealthApi(): HealthApi {
  const { profileUserId, profile, role } = useHealthProfile();
  const scopedProfileUserId =
    role === "owner" ? undefined : (profileUserId ?? profile?.user_id);
  return useMemo(
    () => createHealthApi(scopedProfileUserId),
    [scopedProfileUserId],
  );
}
