import React, { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { fetchMatches } from "../api/client";
import { AskMatchAIPanel } from "../components/AskMatchAIPanel";
import { IconAlert, IconArrowLeft } from "../components/Icons";
import { MatchSummary } from "../types/krikbuzz";

export const AskAIPage: React.FC = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const [matches, setMatches] = useState<MatchSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string>(id ? decodeURIComponent(id) : "");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchMatches()
      .then((list) => {
        if (!active) return;
        setMatches(list);
        if (!selectedId && list.length > 0) {
          const live = list.find((m) => m.status === "live") || list[0];
          setSelectedId(live.id);
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load matches.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedId]);

  const activeMatch = matches.find((m) => m.id === selectedId) || null;

  return (
    <div className="stack-md">
      <div className="page-header" style={{ marginBottom: 4 }}>
        <div>
          <h1 className="page-title">Ask Match AI</h1>
          <p className="page-subtitle">
            Query live match statistics, run rates, wickets, and tactical context.
          </p>
        </div>

        <div className="row-wrap">
          {matches.length > 0 && (
            <>
              <label htmlFor="ai-match-select" className="sr-only">
                Select match
              </label>
              <select
                id="ai-match-select"
                className="select"
                style={{ width: "auto", minWidth: 220 }}
                value={selectedId}
                onChange={(e) => {
                  const next = e.target.value;
                  setSelectedId(next);
                  navigate(`/matches/${encodeURIComponent(next)}/ask`, { replace: true });
                }}
              >
                {matches.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.title} ({m.status})
                  </option>
                ))}
              </select>
            </>
          )}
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
            <strong>Backend offline.</strong> {error} Questions post to{" "}
            <code className="mono">POST /api/matches/:id/ask</code> once connected.
          </div>
        </div>
      )}

      {loading ? (
        <div className="panel">
          <div className="state-box">
            <div className="spinner spinner-lg" />
            <p className="state-desc">Loading matches for Ask AI…</p>
          </div>
        </div>
      ) : (
        <div className="panel">
          <AskMatchAIPanel
            matchId={selectedId || "pending"}
            matchTitle={activeMatch?.title || "Standby (no backend match selected)"}
            tall
          />
        </div>
      )}
    </div>
  );
};
