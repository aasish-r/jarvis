import { useEffect, useState } from "react";
import { listEntryDates } from "../api/journal";

export function useEntryDates(from: string, to: string) {
  const [entryDates, setEntryDates] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    listEntryDates(from, to)
      .then((dates) => setEntryDates(new Set(dates)))
      .catch(() => setEntryDates(new Set()))
      .finally(() => setLoading(false));
  }, [from, to]);

  return { entryDates, loading };
}
