import { useMutation, useQueryClient } from "@tanstack/react-query";
import api from "../api/client";
import type { Suggestion } from "../types/api";

interface Args {
  suggestionId: string;
  parsed_data: Record<string, unknown>;
}

export function useUpdateSuggestion() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ suggestionId, parsed_data }: Args) => {
      const res = await api.patch<Suggestion>(`/suggestions/${suggestionId}`, {
        parsed_data,
      });
      return res.data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["suggestions"] });
    },
  });
}
