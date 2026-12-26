import React from "react";
import { Link } from "react-router-dom";
import { IconAlert, IconArrowLeft, IconRefresh, IconTarget } from "../components/Icons";
import { PredictionPanel } from "../components/PredictionPanel";
import { useMatchesCatalog } from "../hooks/useMatchesCatalog";
import { MatchSummary } from "../types/krikbuzz";

const EMPTY_TARGET_MATCH = (id: string): MatchSummary => ({
  id: id || "pending",
  title: id ? `Match #${id}` : "No match connected",
  status: "upcoming",
  teamA: { name: "Team A", shortName: "TMA" },
  teamB: { name: "Team B", shortName: "TMB" },
  innings: [],
  lastSeq: 0,
});

export const PredictionsPage: React.FC = () => {
  const { matches, selectedId, setSelectedId, activeMatch, loading, error, reload } =
    useMatchesCatalog();

  const targetMatch = activeMatch || EMPTY_TARGET_MATCH(selectedId);

  return (
    <div className="stack-md">
      <div className="page-header" style={{ marginBottom: 4 }}>
        <div>
          <h1 className="page-title row-wrap" style={{ gap: 8 }}>
            <IconTarget size={20} className="text-green" />
            Over Predictions
          </h1>
          <p className="page-subtitle">
            Pick next-over run buckets (0–5, 6–10, 11+) before bowling begins.
          </p>
        </div>

        <div className="row-wrap">
          {matches.length > 0 && (
            <>
              <label htmlFor="pred-match-select" className="sr-only">
                Select match
              </label>
              <select
                id="pred-match-select"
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
          <button type="button" className="btn btn-sm" onClick={reload} disabled={loading}>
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
            <strong>Backend offline.</strong> {error} Submissions require{" "}
            <code className="mono">POST /api/matches/:id/predictions</code>.
          </div>
        </div>
      )}

      <div className="admin-grid">
        <div className="panel">
          <div className="panel-header">
            <h2 className="panel-title">Submit Prediction</h2>
            <span className="mono text-xs text-muted">
              {activeMatch ? activeMatch.title : "Select match when online"}
            </span>
          </div>
          {loading ? (
            <div className="state-box">
              <div className="spinner" />
              <p className="state-desc">Loading matches…</p>
            </div>
          ) : (
            <PredictionPanel match={targetMatch} balls={[]} />
          )}
        </div>

        <div className="panel">
          <div className="panel-header">
            <h2 className="panel-title">How Over Scoring Works</h2>
          </div>
          <div className="panel-body stack-md">
            <div className="detail-cell" style={{ padding: 0, background: "transparent" }}>
              <div className="detail-label">Buckets</div>
              <div className="row-wrap" style={{ marginTop: 6 }}>
                <span className="badge badge-upcoming mono">0-5 runs</span>
                <span className="badge badge-green mono">6-10 runs</span>
                <span className="badge badge-paused mono">11+ runs</span>
              </div>
            </div>
            <p className="text-secondary text-xs" style={{ margin: 0, lineHeight: 1.6 }}>
              Predictions lock once the backend marks the target over closed (HTTP{" "}
              <code className="mono">409</code>). Points and settlement status come strictly from the
              server via <code className="mono">POST /api/matches/:id/predictions</code> and live{" "}
              <code className="mono">WS /ws</code> updates.
            </p>
            <div className="row-wrap">
              <Link to="/leaderboard" className="btn btn-sm">
                View Leaderboard
              </Link>
              <Link to="/login" className="btn btn-sm">
                Sign in
              </Link>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
