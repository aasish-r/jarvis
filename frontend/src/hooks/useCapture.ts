import { useMutation } from "@tanstack/react-query";
import { postCapture } from "../api/fitness";

export function useCapture() {
  return useMutation({
    mutationFn: postCapture,
  });
}
