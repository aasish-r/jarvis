import { useCallback, useEffect, useState } from "react";
import { getSettings, updateSettings } from "../api/settings";
import type { UserSettings, UserSettingsUpdate } from "../types/api";

export function useSettings() {
  const [settings, setSettings] = useState<UserSettings | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    getSettings()
      .then(setSettings)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const update = useCallback(async (data: UserSettingsUpdate) => {
    const updated = await updateSettings(data);
    setSettings(updated);
    return updated;
  }, []);

  return { settings, loading, update };
}
