import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useSearchParams } from "react-router-dom";
import { listHealthProfiles } from "../api/health";
import type { HealthProfile, HealthProfileRole } from "../types/health";

interface HealthProfileContextValue {
  profiles: HealthProfile[];
  profileUserId?: string;
  profile?: HealthProfile;
  role: HealthProfileRole;
  canAdd: boolean;
  canManageRecords: boolean;
  canManageBriefs: boolean;
  canViewPeriod: boolean;
  canAddPeriod: boolean;
  canManagePeriod: boolean;
  setProfileUserId: (profileUserId?: string) => void;
  refreshProfiles: () => Promise<void>;
}

const fallback: HealthProfileContextValue = {
  profiles: [],
  role: "owner",
  canAdd: true,
  canManageRecords: true,
  canManageBriefs: true,
  canViewPeriod: true,
  canAddPeriod: true,
  canManagePeriod: true,
  setProfileUserId: () => {},
  refreshProfiles: async () => {},
};
const HealthProfileContext = createContext<HealthProfileContextValue>(fallback);

export function HealthProfileProvider({ children }: { children: ReactNode }) {
  const [profiles, setProfiles] = useState<HealthProfile[]>([]);
  const [searchParams, setSearchParams] = useSearchParams();
  const refreshProfiles = useCallback(async () => {
    try {
      setProfiles(await listHealthProfiles());
    } catch {
      setProfiles([]);
    }
  }, []);

  useEffect(() => {
    void listHealthProfiles()
      .then(setProfiles)
      .catch(() => setProfiles([]));
  }, []);

  const requestedId = searchParams.get("profile");
  const self = profiles[0];
  const profile = profiles.find((item) => item.user_id === requestedId) ?? self;
  const setProfileUserId = useCallback(
    (profileUserId?: string) => {
      const next = new URLSearchParams(searchParams);
      if (!profileUserId || profileUserId === self?.user_id)
        next.delete("profile");
      else next.set("profile", profileUserId);
      setSearchParams(next);
    },
    [searchParams, self?.user_id, setSearchParams],
  );
  const value = useMemo<HealthProfileContextValue>(() => {
    const role = profile?.role ?? "owner";
    const periodRole = profile?.period_role ?? "none";
    const owner = role === "owner";
    return {
      profiles,
      profileUserId: profile?.user_id,
      profile,
      role,
      canAdd: role !== "viewer",
      canManageRecords: role === "owner" || role === "manager",
      canManageBriefs: role === "owner" || role === "manager",
      canViewPeriod: owner || periodRole !== "none",
      canAddPeriod: owner || periodRole === "contributor" || periodRole === "manager",
      canManagePeriod: owner || periodRole === "manager",
      setProfileUserId,
      refreshProfiles,
    };
  }, [profile, profiles, refreshProfiles, setProfileUserId]);

  return (
    <HealthProfileContext.Provider value={value}>
      {children}
    </HealthProfileContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useHealthProfile() {
  return useContext(HealthProfileContext);
}
