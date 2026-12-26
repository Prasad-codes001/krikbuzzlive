import React, { useState } from "react";
import { Link } from "react-router-dom";
import { IconAlert, IconArrowLeft, IconRefresh, IconTrophy } from "../components/Icons";
import { LeaderboardPanel } from "../components/LeaderboardPanel";
import { useMatchesCatalog } from "../hooks/useMatchesCatalog";

export const LeaderboardPage: React.FC = () => {
  const { matches, selectedId, setSelectedId, loading, error, reload } = useMatchesCatalog();
  const [refreshSignal, setRefreshSignal] = useState(0);

  return (
    <div className="stack-md">
      <div className="page-header" style={{ marginBottom: 4 }}>
        <div>
          <h1 className="page-title row-wrap" style={{ gap: 8 }}>
            <IconTrophy size={20} className="text-green" />
            Leaderboard
          </h1>
          <p className="page-subtitle">
            Live ranking of fans by prediction points and correct calls.
          </p>
        </div>

        <div className="row-wrap">
          {matches.length > 0 && (
            <>
              <label htmlFor="lb-match-select" className="sr-only">
                Select match
              </label>
              <select
                id="lb-match-select"
                className="select"
                style={{ width: "auto", minWidth: 220 }}
                value={selectedId}
                onChange={(e) => setSelectedId(e.target.value)}
              >
                {matches.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.title} ({m.status})
                  </option>
                ))}
              </select>
            </>
          )}
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              reload();
              setRefreshSignal((n) => n + 1);
            }}
            disabled={loading}
          >
            <IconRefresh size={14} />
            Refresh
          </button>
          {selectedId && (
            <Link to={`/matches/${encodeURIComponent(selectedId)}`} className="btn btn-sm">
              <IconArrowLeft size={14} />
              Match Centre
            </Link>
          )}
        </div>
      </div>

      {error && (
        <div className="alert alert-warn" role="status">
          <IconAlert size={15} />
          <div className="alert-content">
            <strong>Backend offline.</strong> {error} Rankings load from{" "}
            <code className="mono">GET /api/matches/:id/leaderboard</code>.
          </div>
        </div>
      )}

      <div className="panel">
        {loading ? (
          <div className="state-box">
            <div className="spinner spinner-lg" />
            <p className="state-desc">Loading match list…</p>
          </div>
        ) : !selectedId ? (
          <div>
            <div className="panel-header">
              <span className="panel-title">
                <IconTrophy size={14} className="text-green" />
                Fan Rankings
              </span>
              <span className="badge badge-completed">Standby</span>
            </div>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th style={{ width: 64 }}>Rank</th>
                    <th>Fan</th>
                    <th className="num">Correct</th>
                    <th className="num">Points</th>
                  </tr>
                </thead>
              </table>
            </div>
            <div className="state-box">
              <div className="state-icon">
                <IconTrophy size={18} />
              </div>
              <h2 className="state-title">Waiting for match rankings</h2>
              <p className="state-desc">
                Once connected to the backend, fans are ranked by points and correct predictions,
                with your signed-in row highlighted automatically.
              </p>
              <Link to="/predictions" className="btn btn-sm">
                Go to Predictions
              </Link>
            </div>
          </div>
        ) : (
          <LeaderboardPanel
            matchId={selectedId}
            liveEntries={null}
            refreshSignal={refreshSignal}
          />
        )}
      </div>
    </div>
  );
};
