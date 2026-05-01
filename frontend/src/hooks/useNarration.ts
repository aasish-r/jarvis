import { useEffect, useState } from "react";
import { getTodayNarration } from "../api/narration";
import type { NarrationResponse } from "../types/api";

export function useNarration() {
  const [narration, setNarration] = useState<NarrationResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  useEffect(() => {
    getTodayNarration()
      .then(setNarration)
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, []);

  return { narration, loading, error };
}
