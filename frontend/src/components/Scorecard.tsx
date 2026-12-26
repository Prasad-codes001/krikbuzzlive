import React, { useMemo, useState } from "react";
import { BallEvent, InningsSummary, MatchSummary } from "../types/krikbuzz";
import { formatInningsScore, formatRate } from "../utils/format";
import { IconTable } from "./Icons";

interface ScorecardProps {
  match: MatchSummary;
  innings: InningsSummary[];
  balls: BallEvent[];
  loading: boolean;
}

export const Scorecard: React.FC<ScorecardProps> = ({
  match,
  innings,
  balls,
  loading,
}) => {
  const [selectedIdx, setSelectedIdx] = useState(0);

  const safeIdx = selectedIdx < innings.length ? selectedIdx : 0;
  const activeInnings = innings[safeIdx] || null;

  // Compute factual per-innings summary strictly from recorded ball events if backend omits full scorecard tables
  const derivedByInnings = useMemo(() => {
    const map = new Map<number, { runs: number; wickets: number; extras: number; fours: number; sixes: number; ballsCount: number }>();
    for (const b of balls) {
      const cur = map.get(b.innings) || { runs: 0, wickets: 0, extras: 0, fours: 0, sixes: 0, ballsCount: 0 };
      cur.runs += b.runs + b.extras;
      cur.extras += b.extras;
      if (b.isWicket) cur.wickets += 1;
      if (b.kind === "four") cur.fours += 1;
      if (b.kind === "six") cur.sixes += 1;
      cur.ballsCount += 1;
      map.set(b.innings, cur);
    }
    return map;
  }, [balls]);

  if (loading && innings.length === 0) {
    return (
      <div className="state-box">
        <div className="spinner spinner-lg" />
        <p className="state-desc">Loading scorecard…</p>
      </div>
    );
  }

  if (!activeInnings) {
    return (
      <div>
        <div className="state-box">
          <div className="state-icon">
            <IconTable size={18} />
          </div>
          <h3 className="state-title">Detailed scorecard unavailable</h3>
          <p className="state-desc">
            The backend has not provided innings batting/bowling tables for this match yet.
            {match.statusText ? ` Status: ${match.statusText}` : ""}
          </p>
        </div>

        {derivedByInnings.size > 0 && (
          <div>
            <h4 className="scorecard-section-title">Summary from received ball feed</h4>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Innings</th>
                    <th className="num">Runs/Wkts</th>
                    <th className="num">Extras</th>
                    <th className="num">4s</th>
                    <th className="num">6s</th>
                    <th className="num">Events</th>
                  </tr>
                </thead>
                <tbody>
                  {Array.from(derivedByInnings.entries()).map(([innNo, s]) => (
                    <tr key={innNo}>
                      <td>Innings {innNo}</td>
                      <td className="num">
                        {s.runs}/{s.wickets}
                      </td>
                      <td className="num">{s.extras}</td>
                      <td className="num">{s.fours}</td>
                      <td className="num">{s.sixes}</td>
                      <td className="num">{s.ballsCount}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    );
  }

  const batters = activeInnings.batting || [];
  const bowlers = activeInnings.bowling || [];
  const fow = activeInnings.fallOfWickets || [];
  const extras = activeInnings.extras;

  return (
    <div>
      {innings.length > 1 && (
        <div className="tab-bar" role="tablist" aria-label="Innings selector">
          {innings.map((inn, idx) => (
            <button
              key={`${inn.number}-${inn.team}`}
              type="button"
              role="tab"
              aria-selected={idx === safeIdx}
              className={`tab-btn${idx === safeIdx ? " active" : ""}`}
              onClick={() => setSelectedIdx(idx)}
            >
              <span>{inn.shortName || inn.team}</span>
              <span className="mono text-muted">
                {formatInningsScore(inn.runs, inn.wickets)}
              </span>
            </button>
          ))}
        </div>
      )}

      <div className="scorecard-summary-row">
        <div>
          <strong>{activeInnings.team}</strong>
          <span className="text-muted"> · Innings {activeInnings.number}</span>
        </div>
        <div className="mono">
          <strong>{formatInningsScore(activeInnings.runs, activeInnings.wickets)}</strong>
          {activeInnings.overs && <span className="text-secondary"> ({activeInnings.overs} ov)</span>}
          {activeInnings.runRate !== undefined && activeInnings.runRate !== null && (
            <span className="text-muted"> · RR {formatRate(activeInnings.runRate)}</span>
          )}
        </div>
      </div>

      {activeInnings.highlights?.length === 3 && (
        <section aria-label="AI innings highlights">
          <h4 className="scorecard-section-title">AI innings highlights</h4>
          <ol className="panel-body stack-sm text-xs text-secondary">
            {activeInnings.highlights.map((highlight, index) => (
              <li key={`${activeInnings.number}-${index}`}>{highlight}</li>
            ))}
          </ol>
        </section>
      )}

      {/* Batting table */}
      <h4 className="scorecard-section-title">Batting</h4>
      {batters.length === 0 ? (
        <div className="panel-body text-secondary text-xs">
          Batting entries not provided by backend for this innings.
        </div>
      ) : (
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>Batter</th>
                <th className="num">R</th>
                <th className="num">B</th>
                <th className="num">4s</th>
                <th className="num">6s</th>
                <th className="num">SR</th>
              </tr>
            </thead>
            <tbody>
              {batters.map((row) => (
                <tr key={row.name} className={row.isOnStrike ? "highlight-row" : undefined}>
                  <td>
                    <div className="batter-name">
                      {row.name}
                      {row.isOnStrike ? " *" : ""}
                    </div>
                    <div className="batter-dismissal">{row.dismissal}</div>
                  </td>
                  <td className="num">
                    <strong>{row.runs}</strong>
                  </td>
                  <td className="num">{row.balls}</td>
                  <td className="num">{row.fours}</td>
                  <td className="num">{row.sixes}</td>
                  <td className="num">{row.strikeRate !== null ? row.strikeRate.toFixed(1) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Extras & Total */}
      <div className="scorecard-summary-row">
        <span className="text-secondary">Extras</span>
        <span className="mono">
          {extras ? (
            <>
              <strong>{extras.total}</strong>
              {(extras.wides !== undefined ||
                extras.noBalls !== undefined ||
                extras.byes !== undefined ||
                extras.legByes !== undefined) && (
                <span className="text-muted">
                  {" "}
                  (w {extras.wides ?? 0}, nb {extras.noBalls ?? 0}, b {extras.byes ?? 0}, lb{" "}
                  {extras.legByes ?? 0}
                  {extras.penalties ? `, p ${extras.penalties}` : ""})
                </span>
              )}
            </>
          ) : (
            "—"
          )}
        </span>
      </div>
      <div className="scorecard-summary-row" style={{ background: "rgba(0,0,0,0.16)" }}>
        <strong>Total</strong>
        <span className="mono">
          <strong>{formatInningsScore(activeInnings.runs, activeInnings.wickets)}</strong>
          {activeInnings.overs && (
            <span className="text-secondary"> ({activeInnings.overs} overs)</span>
          )}
        </span>
      </div>

      {/* Fall of wickets */}
      {fow.length > 0 && (
        <>
          <h4 className="scorecard-section-title">Fall of Wickets</h4>
          <div className="fow-list">
            {fow.map((item) => (
              <span key={`${item.wicketNumber}-${item.score}`} className="fow-item mono">
                {item.score}
                {item.batter ? ` (${item.batter}` : ""}
                {item.over ? `${item.batter ? ", " : " ("}${item.over} ov)` : item.batter ? ")" : ""}
              </span>
            ))}
          </div>
        </>
      )}

      {/* Bowling table */}
      <h4 className="scorecard-section-title">Bowling</h4>
      {bowlers.length === 0 ? (
        <div className="panel-body text-secondary text-xs">
          Bowling entries not provided by backend for this innings.
        </div>
      ) : (
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>Bowler</th>
                <th className="num">O</th>
                <th className="num">M</th>
                <th className="num">R</th>
                <th className="num">W</th>
                <th className="num">Econ</th>
              </tr>
            </thead>
            <tbody>
              {bowlers.map((row) => (
                <tr key={row.name}>
                  <td>
                    <span className="batter-name">{row.name}</span>
                  </td>
                  <td className="num">{row.overs}</td>
                  <td className="num">{row.maidens}</td>
                  <td className="num">{row.runs}</td>
                  <td className="num">
                    <strong>{row.wickets}</strong>
                  </td>
                  <td className="num">{row.economy !== null ? row.economy.toFixed(2) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Match summary */}
      {(match.toss || match.venue || match.result || match.statusText) && (
        <>
          <h4 className="scorecard-section-title">Match Info</h4>
          <div className="panel-body stack-sm text-xs text-secondary">
            {match.venue && (
              <div>
                <strong className="text-primary">Venue:</strong> {match.venue}
              </div>
            )}
            {match.toss && (
              <div>
                <strong className="text-primary">Toss:</strong> {match.toss}
              </div>
            )}
            {(match.result || match.statusText) && (
              <div>
                <strong className="text-primary">Summary:</strong> {match.result || match.statusText}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
};
