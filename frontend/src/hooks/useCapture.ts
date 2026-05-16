import { useMutation, useQueryClient } from "@tanstack/react-query";
import { postCapture } from "../api/fitness";

export function useCapture() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: postCapture,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["fitness"] });
      qc.invalidateQueries({ queryKey: ["suggestions"] });
      qc.invalidateQueries({ queryKey: ["suggestionsCount"] });
    },
  });
}
