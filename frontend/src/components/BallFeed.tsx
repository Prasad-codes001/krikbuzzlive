import React, { useMemo, useState } from "react";
import { BallEvent } from "../types/krikbuzz";
import { formatTime } from "../utils/format";
import { IconActivity, IconAlert, IconRefresh } from "./Icons";

interface BallFeedProps {
  balls: BallEvent[];
  loading: boolean;
  error: string | null;
  lastSeq: number;
  onRefresh: () => void;
}

interface OverGroup {
  key: string;
  innings: number;
  over: number;
  runsInOver: number;
  wicketsInOver: number;
  balls: BallEvent[];
}

export const BallFeed: React.FC<BallFeedProps> = ({
  balls,
  loading,
  error,
  lastSeq,
  onRefresh,
}) => {
  const [newestFirst, setNewestFirst] = useState(true);
  const [filterKind, setFilterKind] = useState<"all" | "boundaries" | "wickets">("all");

  const filtered = useMemo(() => {
    if (filterKind === "boundaries") {
      return balls.filter((b) => b.kind === "four" || b.kind === "six");
    }
    if (filterKind === "wickets") {
      return balls.filter((b) => b.isWicket);
    }
    return balls;
  }, [balls, filterKind]);

  const overGroups = useMemo<OverGroup[]>(() => {
    const map = new Map<string, OverGroup>();
    for (const b of filtered) {
      const key = `${b.innings}-${b.over}`;
      let g = map.get(key);
      if (!g) {
        g = {
          key,
          innings: b.innings,
          over: b.over,
          runsInOver: 0,
          wicketsInOver: 0,
          balls: [],
        };
        map.set(key, g);
      }
      g.runsInOver += b.runs + b.extras;
      if (b.isWicket) g.wicketsInOver += 1;
      g.balls.push(b);
    }
    const groups = Array.from(map.values()).map((g) => ({
      ...g,
      balls: newestFirst ? [...g.balls].sort((a, b) => b.seq - a.seq) : g.balls,
    }));
    groups.sort((a, b) => {
      if (a.innings !== b.innings) return newestFirst ? b.innings - a.innings : a.innings - b.innings;
      return newestFirst ? b.over - a.over : a.over - b.over;
    });
    return groups;
  }, [filtered, newestFirst]);

  return (
    <div>
      <div className="panel-header" style={{ flexWrap: "wrap" }}>
        <div className="segmented" role="tablist" aria-label="Commentary filter">
          {(
            [
              ["all", "All balls"],
              ["boundaries", "4s & 6s"],
              ["wickets", "Wickets"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={filterKind === id}
              className={`seg-btn${filterKind === id ? " active" : ""}`}
              onClick={() => setFilterKind(id)}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="row-wrap">
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => setNewestFirst((v) => !v)}
          >
            {newestFirst ? "Newest first" : "Oldest first"}
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={onRefresh}
            disabled={loading}
            aria-label="Refresh ball commentary"
          >
            <IconRefresh size={14} />
            Sync
          </button>
        </div>
      </div>

      {error && (
        <div style={{ padding: "12px 16px 0" }}>
          <div className="alert alert-error" role="alert">
            <IconAlert size={15} />
            <div className="alert-content">{error}</div>
          </div>
        </div>
      )}

      {loading && balls.length === 0 ? (
        <div className="state-box">
          <div className="spinner spinner-lg" />
          <p className="state-desc">Loading ball-by-ball feed…</p>
        </div>
      ) : balls.length === 0 ? (
        <div className="state-box">
          <div className="state-icon">
            <IconActivity size={18} />
          </div>
          <h3 className="state-title">No deliveries recorded yet</h3>
          <p className="state-desc">
            Waiting for ball events from the live WebSocket stream and{" "}
            <code className="mono">/balls?since={lastSeq}</code>.
          </p>
        </div>
      ) : overGroups.length === 0 ? (
        <div className="state-box">
          <h3 className="state-title">No matching deliveries</h3>
          <p className="state-desc">Try switching back to All balls.</p>
        </div>
      ) : (
        <div className="feed-list" aria-live="polite" aria-relevant="additions">
          {overGroups.map((group) => (
            <React.Fragment key={group.key}>
              <div className="over-divider">
                <span>
                  Inn {group.innings} · Over {group.over + 1}
                </span>
                <span className="mono">
                  {group.runsInOver} run{group.runsInOver === 1 ? "" : "s"}
                  {group.wicketsInOver > 0 ? ` · ${group.wicketsInOver} wkt` : ""}
                </span>
              </div>
              {group.balls.map((b) => (
                <div
                  key={b.id}
                  className={`ball-row${
                    b.isWicket ? " is-wicket" : b.kind === "six" ? " is-six" : b.kind === "four" ? " is-four" : ""
                  }`}
                >
                  <div className="ball-over">{b.overLabel}</div>
                  <div>
                    <span className={`ball-chip ${b.kind}`}>{b.badge}</span>
                  </div>
                  <div className="ball-body">
                    <div className="ball-commentary">{b.commentary}</div>
                    <div className="ball-meta">
                      {b.scoreLabel && <span className="mono">Score {b.scoreLabel}</span>}
                      {b.extraType && <span>Extra: {b.extraType}</span>}
                      {b.timestamp && <span className="mono">{formatTime(b.timestamp)}</span>}
                      <span className="mono text-muted">#{b.seq}</span>
                    </div>
                  </div>
                </div>
              ))}
            </React.Fragment>
          ))}
        </div>
      )}
    </div>
  );
};
