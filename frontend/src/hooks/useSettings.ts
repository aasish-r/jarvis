import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getSettings, updateSettings } from "../api/settings";
import type { UserSettingsUpdate } from "../types/settings";

export function useSettings() {
  const queryClient = useQueryClient();

  const { data: settings = null, isLoading: loading } = useQuery({
    queryKey: ["settings"],
    queryFn: getSettings,
  });

  const mutation = useMutation({
    mutationFn: (data: UserSettingsUpdate) => updateSettings(data),
    onSuccess: (updated) => {
      queryClient.setQueryData(["settings"], updated);
    },
  });

  return { settings, loading, update: mutation.mutateAsync };
}
