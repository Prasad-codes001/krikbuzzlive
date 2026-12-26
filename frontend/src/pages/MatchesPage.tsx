import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { fetchMatches } from "../api/client";
import { TeamEmblem } from "../components/TeamEmblem";
import { IconAlert, IconList, IconRefresh, IconSearch } from "../components/Icons";
import { MatchStatus, MatchSummary } from "../types/krikbuzz";
import { deriveTeamScore, formatDateTime, formatRate, matchStatusLabel } from "../utils/format";

type FilterTab = "all" | "live" | "upcoming" | "completed";

export const MatchesPage: React.FC = () => {
  const [matches, setMatches] = useState<MatchSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<FilterTab>("all");
  const [query, setQuery] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await fetchMatches();
      setMatches(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to fetch matches.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const counts = useMemo(() => {
    const c = { all: matches.length, live: 0, upcoming: 0, completed: 0 };
    for (const m of matches) {
      if (m.status === "live" || m.status === "paused") c.live += 1;
      else if (m.status === "upcoming") c.upcoming += 1;
      else if (m.status === "completed") c.completed += 1;
    }
    return c;
  }, [matches]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return matches
      .filter((m) => {
        if (tab === "live") return m.status === "live" || m.status === "paused";
        if (tab === "upcoming") return m.status === "upcoming";
        if (tab === "completed") return m.status === "completed";
        return true;
      })
      .filter((m) => {
        if (!q) return true;
        return (
          m.title.toLowerCase().includes(q) ||
          m.teamA.name.toLowerCase().includes(q) ||
          m.teamB.name.toLowerCase().includes(q) ||
          (m.series || "").toLowerCase().includes(q) ||
          (m.venue || "").toLowerCase().includes(q)
        );
      });
  }, [matches, tab, query]);

  const badgeClass = (status: MatchStatus) =>
    status === "live"
      ? "badge-live"
      : status === "paused"
        ? "badge-paused"
        : status === "completed"
          ? "badge-completed"
          : "badge-upcoming";

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Matches</h1>
          <p className="page-subtitle">
            Real-time scores, ball-by-ball commentary, over predictions, and fan chat.
          </p>
        </div>
        <button type="button" className="btn btn-sm" onClick={load} disabled={loading}>
          <IconRefresh size={14} />
          Refresh
        </button>
      </div>

      <div className="toolbar">
        <div className="segmented" role="tablist" aria-label="Filter matches by status">
          {(
            [
              ["all", "All"],
              ["live", "Live"],
              ["upcoming", "Upcoming"],
              ["completed", "Completed"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              className={`seg-btn${tab === id ? " active" : ""}`}
              onClick={() => setTab(id)}
            >
              <span>{label}</span>
              <span className="seg-count">{counts[id]}</span>
            </button>
          ))}
        </div>

        <div className="search-wrap">
          <IconSearch size={14} className="search-icon" />
          <label htmlFor="match-search" className="sr-only">
            Search matches
          </label>
          <input
            id="match-search"
            className="input"
            placeholder="Search team, series, venue…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
      </div>

      {error && matches.length > 0 && (
        <div className="alert alert-error" style={{ marginBottom: 14 }} role="alert">
          <IconAlert size={16} />
          <div className="alert-content">
            <strong>Refresh failed.</strong> {error}
          </div>
          <button type="button" className="btn btn-sm" onClick={load}>
            Retry
          </button>
        </div>
      )}

      {loading && matches.length === 0 ? (
        <div className="matches-grid" aria-busy="true">
          {[1, 2, 3].map((i) => (
            <div key={i} className="panel" style={{ padding: 16 }}>
              <div className="skeleton" style={{ height: 14, width: "55%", marginBottom: 16 }} />
              <div className="skeleton" style={{ height: 28, width: "100%", marginBottom: 10 }} />
              <div className="skeleton" style={{ height: 28, width: "100%", marginBottom: 16 }} />
              <div className="skeleton" style={{ height: 14, width: "70%" }} />
            </div>
          ))}
        </div>
      ) : error && matches.length === 0 ? (
        <div className="panel offline-panel" role="alert">
          <div className="offline-head">
            <div className="offline-icon">
              <IconAlert size={18} />
            </div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <h2 className="state-title" style={{ marginBottom: 3 }}>
                Backend connection unavailable
              </h2>
              <p className="text-secondary" style={{ margin: 0, fontSize: 12.5 }}>
                {error}
              </p>
            </div>
            <div className="row-wrap">
              <button type="button" className="btn btn-primary btn-sm" onClick={load}>
                <IconRefresh size={14} />
                Retry
              </button>
              <Link to="/login" className="btn btn-sm">
                Sign in
              </Link>
            </div>
          </div>

          <div className="offline-modules">
            {[
              ["Scoreboard & Feed", "Open Match Centre →", "/matches/live"],
              ["Scorecards", "Batting, bowling & FoW →", "/matches/live?tab=scorecard"],
              ["Predictions", "0–5, 6–10, 11+ buckets →", "/predictions"],
              ["Leaderboard", "Fan points ranking →", "/leaderboard"],
              ["Fan Chat", "Match discussion →", "/chat"],
              ["Ask Match AI", "Match-grounded Q&A →", "/ask"],
            ].map(([name, meta, to]) => (
              <Link key={name} to={to} className="offline-module-item offline-module-link">
                <span className="offline-module-name">{name}</span>
                <span className="mono text-xs text-green">{meta}</span>
              </Link>
            ))}
          </div>
        </div>
      ) : filtered.length === 0 ? (
        <div className="panel">
          <div className="state-box">
            <div className="state-icon">
              <IconList size={18} />
            </div>
            <h2 className="state-title">
              {matches.length === 0 ? "No matches scheduled" : "No matches match your filter"}
            </h2>
            <p className="state-desc">
              {matches.length === 0
                ? "Connected to the backend, but no matches have been created yet."
                : "Try clearing the search query or switching to the All tab."}
            </p>
            {(query || tab !== "all") && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  setQuery("");
                  setTab("all");
                }}
              >
                Clear filters
              </button>
            )}
          </div>
        </div>
      ) : (
        <div className="matches-grid">
          {filtered.map((m) => {
            const scoreA = deriveTeamScore(m, m.teamA.name, m.teamA.shortName);
            const scoreB = deriveTeamScore(m, m.teamB.name, m.teamB.shortName);
            const fallbackSingleScore =
              !scoreA.score && !scoreB.score && m.scoreText ? m.scoreText : null;

            return (
              <Link
                key={m.id}
                to={`/matches/${encodeURIComponent(m.id)}`}
                className={`match-card${m.status === "live" ? " is-live" : ""}`}
              >
                <div className="match-card-top">
                  <span className="match-card-series">
                    {[m.series, m.format, m.venue].filter(Boolean).join(" · ") || `Match #${m.id}`}
                  </span>
                  <span className={`badge ${badgeClass(m.status)}`}>
                    {m.status === "live" && <span className="status-dot live-red" />}
                    {matchStatusLabel(m.status)}
                  </span>
                </div>

                <div className="match-card-teams">
                  <div className="match-team-row">
                    <div className="match-team-left">
                      <TeamEmblem team={m.teamA} size="sm" />
                      <span className="match-team-name">{m.teamA.name}</span>
                    </div>
                    <div className="match-team-score">
                      {scoreA.score || (fallbackSingleScore ? fallbackSingleScore : "—")}
                      {(scoreA.overs || (fallbackSingleScore && m.overs)) && (
                        <span className="match-team-overs">
                          ({scoreA.overs || m.overs})
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="match-team-row">
                    <div className="match-team-left">
                      <TeamEmblem team={m.teamB} size="sm" />
                      <span className="match-team-name">{m.teamB.name}</span>
                    </div>
                    <div className="match-team-score">
                      {scoreB.score || "—"}
                      {scoreB.overs && (
                        <span className="match-team-overs">({scoreB.overs})</span>
                      )}
                    </div>
                  </div>
                </div>

                <div className="match-card-foot">
                  <span className={`match-card-status${m.status === "live" ? "" : " muted"}`}>
                    {m.statusText ||
                      m.result ||
                      (m.toss ? m.toss : m.startTime ? formatDateTime(m.startTime) : "Match centre")}
                  </span>
                  <div className="row-wrap" style={{ gap: 8 }}>
                    {m.runRate !== null && m.runRate !== undefined && (
                      <span className="mono text-xs text-muted">CRR {formatRate(m.runRate)}</span>
                    )}
                    <span className="match-card-cta">Open →</span>
                  </div>
                </div>
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
};
