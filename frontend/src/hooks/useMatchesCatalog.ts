import { useCallback, useEffect, useState } from "react";
import { fetchMatches } from "../api/client";
import { MatchSummary } from "../types/krikbuzz";

export function useMatchesCatalog(initialId = "") {
  const [matches, setMatches] = useState<MatchSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string>(initialId);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await fetchMatches();
      setMatches(list);
      setSelectedId((prev) => {
        if (prev) return prev;
        const live = list.find((m) => m.status === "live") || list[0];
        return live ? live.id : "";
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Backend unavailable.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const activeMatch = matches.find((m) => m.id === selectedId) || null;

  return {
    matches,
    selectedId,
    setSelectedId,
    activeMatch,
    loading,
    error,
    reload: load,
  };
}
