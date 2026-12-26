import React, { useCallback, useEffect, useState } from "react";
import { fetchLeaderboard } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { LeaderboardEntry } from "../types/krikbuzz";
import { IconAlert, IconRefresh, IconTrophy } from "./Icons";

interface LeaderboardPanelProps {
  matchId: string;
  liveEntries: LeaderboardEntry[] | null;
  refreshSignal?: number;
}

export const LeaderboardPanel: React.FC<LeaderboardPanelProps> = ({
  matchId,
  liveEntries,
  refreshSignal = 0,
}) => {
  const { user } = useAuth();
  const [entries, setEntries] = useState<LeaderboardEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchLeaderboard(matchId, user);
      setEntries(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load leaderboard");
    } finally {
      setLoading(false);
    }
  }, [matchId, user]);

  useEffect(() => {
    load();
  }, [load, refreshSignal]);

  useEffect(() => {
    if (liveEntries) {
      setEntries(liveEntries);
      setLoading(false);
    }
  }, [liveEntries]);

  return (
    <div>
      <div className="panel-header">
        <span className="panel-title">
          <IconTrophy size={14} className="text-green" />
          Fan Rankings
        </span>
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          onClick={load}
          disabled={loading}
          aria-label="Refresh leaderboard"
        >
          <IconRefresh size={14} />
        </button>
      </div>

      {error && (
        <div style={{ padding: "12px 14px 0" }}>
          <div className="alert alert-error" role="alert">
            <IconAlert size={15} />
            <div className="alert-content">{error}</div>
          </div>
        </div>
      )}

      {loading && entries.length === 0 ? (
        <div className="state-box">
          <div className="spinner" />
          <p className="state-desc">Loading rankings…</p>
        </div>
      ) : entries.length === 0 ? (
        <div className="state-box">
          <div className="state-icon">
            <IconTrophy size={16} />
          </div>
          <h3 className="state-title">No rankings yet</h3>
          <p className="state-desc">
            Scores will appear here once predictions are settled for this match.
          </p>
        </div>
      ) : (
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th style={{ width: 46 }}>#</th>
                <th>Fan</th>
                <th className="num">Correct</th>
                <th className="num">Pts</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((row) => (
                <tr
                  key={`${row.rank}-${row.userId || row.username}`}
                  className={row.isCurrentUser ? "highlight-row" : undefined}
                >
                  <td className="mono text-secondary">{row.rank}</td>
                  <td>
                    <span style={{ fontWeight: row.isCurrentUser ? 700 : 500 }}>
                      {row.username}
                    </span>
                    {row.isCurrentUser && (
                      <span className="badge badge-green" style={{ marginLeft: 6 }}>
                        You
                      </span>
                    )}
                  </td>
                  <td className="num">
                    {row.correctPredictions !== null ? row.correctPredictions : "—"}
                  </td>
                  <td className="num">
                    <strong>{row.points}</strong>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
