import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { fetchMatches } from "../api/client";
import { AskMatchAIPanel } from "../components/AskMatchAIPanel";
import { BallFeed } from "../components/BallFeed";
import { FanChatPanel } from "../components/FanChatPanel";
import {
  IconActivity,
  IconAlert,
  IconArrowLeft,
  IconMessage,
  IconRefresh,
  IconSpark,
  IconTable,
  IconTarget,
  IconTrophy,
} from "../components/Icons";
import { LeaderboardPanel } from "../components/LeaderboardPanel";
import { PredictionPanel } from "../components/PredictionPanel";
import { Scorecard } from "../components/Scorecard";
import { TeamEmblem } from "../components/TeamEmblem";
import { WicketPushButton } from "../components/WicketPushButton";
import { useAuth } from "../context/AuthContext";
import { useMatchStream } from "../hooks/useMatchStream";
import { MatchSummary } from "../types/krikbuzz";
import {
  deriveTeamScore,
  formatDateTime,
  formatInningsScore,
  formatRate,
  matchStatusLabel,
  streamStatusLabel,
} from "../utils/format";

type MainTab = "commentary" | "scorecard" | "details" | "ai";
type RailTab = "predict" | "leaderboard" | "chat";
type MobileTab = "commentary" | "scorecard" | "details" | "predict" | "leaderboard" | "chat" | "ai";

export const MatchCentrePage: React.FC = () => {
  const { id = "" } = useParams();
  const [searchParams] = useSearchParams();
  const matchId = decodeURIComponent(id);
  const { user } = useAuth();

  const initialTabParam = searchParams.get("tab");
  const resolvedMainTab: MainTab =
    initialTabParam === "scorecard" || initialTabParam === "details" || initialTabParam === "ai"
      ? initialTabParam
      : "commentary";
  const resolvedMobileTab: MobileTab =
    initialTabParam === "scorecard" ||
    initialTabParam === "details" ||
    initialTabParam === "predict" ||
    initialTabParam === "leaderboard" ||
    initialTabParam === "chat" ||
    initialTabParam === "ai"
      ? initialTabParam
      : "commentary";

  const [baseMatch, setBaseMatch] = useState<MatchSummary | null>(null);
  const [loadingMatch, setLoadingMatch] = useState(true);
  const [matchError, setMatchError] = useState<string | null>(null);

  const [mainTab, setMainTab] = useState<MainTab>(resolvedMainTab);
  const [railTab, setRailTab] = useState<RailTab>("predict");
  const [mobileTab, setMobileTab] = useState<MobileTab>(resolvedMobileTab);
  const [lbRefresh, setLbRefresh] = useState(0);

  const loadMatchMeta = useCallback(async () => {
    setLoadingMatch(true);
    setMatchError(null);
    try {
      const list = await fetchMatches();
      const found = list.find((m) => m.id === matchId) || null;
      if (!found) {
        setMatchError(`Match "${matchId}" was not found in GET /api/matches.`);
      }
      setBaseMatch(found);
    } catch (err) {
      setMatchError(err instanceof Error ? err.message : "Unable to load match metadata.");
    } finally {
      setLoadingMatch(false);
    }
  }, [matchId]);

  useEffect(() => {
    loadMatchMeta();
  }, [loadMatchMeta]);

  const stream = useMatchStream({
    matchId,
    currentUser: user,
    enabled: Boolean(matchId),
  });

  const isConnectedMatch = Boolean(baseMatch || stream.liveMatch);

  const match: MatchSummary = useMemo(() => {
    if (stream.liveMatch && baseMatch) {
      return {
        ...baseMatch,
        ...stream.liveMatch,
        innings: stream.liveInnings ?? (stream.liveMatch.innings.length > 0 ? stream.liveMatch.innings : baseMatch.innings),
      };
    }
    if (stream.liveMatch) return stream.liveMatch;
    if (baseMatch) {
      return {
        ...baseMatch,
        innings: stream.liveInnings ?? baseMatch.innings,
      };
    }
    return {
      id: matchId || "live",
      title: `Match #${matchId || "live"}`,
      status: "upcoming",
      statusText: "Awaiting backend match snapshot",
      teamA: { name: "Team A", shortName: "TMA" },
      teamB: { name: "Team B", shortName: "TMB" },
      innings: stream.liveInnings ?? [],
      lastSeq: stream.lastSeq,
    };
  }, [baseMatch, matchId, stream.lastSeq, stream.liveMatch, stream.liveInnings]);

  // Recent 12 balls for the compact ticker
  const recentBalls = useMemo(() => stream.balls.slice(-12), [stream.balls]);

  // Derive live score snapshot from latest ball if backend match summary lags behind WS event
  const latestBall = stream.balls.length > 0 ? stream.balls[stream.balls.length - 1] : null;
  const inningsList = match.innings || [];

  if (loadingMatch && !isConnectedMatch) {
    return (
      <div className="panel">
        <div className="state-box">
          <div className="spinner spinner-lg" />
          <p className="state-desc">Loading match centre…</p>
        </div>
      </div>
    );
  }

  const scoreA = deriveTeamScore(match, match.teamA.name, match.teamA.shortName);
  const scoreB = deriveTeamScore(match, match.teamB.name, match.teamB.shortName);

  const primaryScore =
    match.scoreText ||
    latestBall?.scoreLabel ||
    (match.runs !== null && match.runs !== undefined
      ? formatInningsScore(match.runs, match.wickets)
      : scoreA.score || "—");
  const primaryOvers = match.overs || latestBall?.overLabel || scoreA.overs || null;

  const isWsLive = stream.streamStatus === "live";
  const isWsWarn =
    stream.streamStatus === "connecting" || stream.streamStatus === "reconnecting";

  return (
    <div>
      <div className="crumb-row">
        <Link to="/" className="crumb-link">
          <IconArrowLeft size={14} />
          All Matches
        </Link>
        <div className="row-wrap">
          <span className="mono text-xs text-muted">seq #{stream.lastSeq}</span>
          <WicketPushButton matchId={matchId} />
          {!isWsLive && (
            <button type="button" className="btn btn-sm" onClick={stream.reconnectNow}>
              <IconRefresh size={13} />
              Reconnect WS
            </button>
          )}
        </div>
      </div>

      {!isConnectedMatch && matchError && (
        <div className="alert alert-warn" style={{ marginBottom: 12 }} role="status">
          <IconAlert size={15} />
          <div className="alert-content">
            <strong>Standby mode (backend offline).</strong> {matchError} Showing empty match centre controls without mock scores.
          </div>
          <button type="button" className="btn btn-sm" onClick={loadMatchMeta}>
            Retry
          </button>
        </div>
      )}

      {/* Prominent Broadcast Scoreboard */}
      <section className="scoreboard" aria-label="Live scoreboard">
        <div className="scoreboard-meta">
          <div className="scoreboard-meta-left">
            <span
              className={`badge ${
                match.status === "live"
                  ? "badge-live"
                  : match.status === "paused"
                    ? "badge-paused"
                    : match.status === "completed"
                      ? "badge-completed"
                      : "badge-upcoming"
              }`}
            >
              {match.status === "live" && <span className="status-dot live-red" />}
              {matchStatusLabel(match.status)}
            </span>
            <span>
              {[match.series, match.format, match.venue].filter(Boolean).join(" · ") ||
                match.title}
            </span>
          </div>

          <div className="scoreboard-meta-right">
            <span
              className={`ws-indicator ${
                isWsLive ? "live" : isWsWarn ? "reconnecting" : "disconnected"
              }`}
              role="status"
            >
              <span
                className={`status-dot ${isWsLive ? "live" : isWsWarn ? "warn" : "error"}`}
              />
              {streamStatusLabel(stream.streamStatus, stream.reconnectAttempt)}
            </span>
          </div>
        </div>

        <div className="scoreboard-main">
          <div className="score-teams">
            <div className="score-team-line">
              <div className="score-team-identity">
                <TeamEmblem team={match.teamA} size="lg" />
                <div style={{ minWidth: 0 }}>
                  <div className="score-team-title">{match.teamA.name}</div>
                  {match.battingTeam &&
                    match.battingTeam.toLowerCase() === match.teamA.name.toLowerCase() && (
                      <div className="score-team-sub">Batting</div>
                    )}
                </div>
              </div>
              <div className="score-figures">
                <span className="score-big">{scoreA.score || primaryScore}</span>
                {(scoreA.overs || primaryOvers) && (
                  <span className="score-overs">({scoreA.overs || primaryOvers} ov)</span>
                )}
              </div>
            </div>

            <div className="score-team-line">
              <div className="score-team-identity">
                <TeamEmblem team={match.teamB} size="lg" />
                <div style={{ minWidth: 0 }}>
                  <div className="score-team-title">{match.teamB.name}</div>
                  {match.battingTeam &&
                    match.battingTeam.toLowerCase() === match.teamB.name.toLowerCase() && (
                      <div className="score-team-sub">Batting</div>
                    )}
                </div>
              </div>
              <div className="score-figures">
                <span className={`score-big${scoreB.score ? "" : " secondary"}`}>
                  {scoreB.score || "—"}
                </span>
                {scoreB.overs && <span className="score-overs">({scoreB.overs} ov)</span>}
              </div>
            </div>
          </div>

          <div className="score-metrics">
            <div className="metric-box">
              <div className="metric-label">CRR</div>
              <div className="metric-value">{formatRate(match.runRate)}</div>
            </div>
            <div className="metric-box">
              <div className="metric-label">RRR</div>
              <div className="metric-value">{formatRate(match.requiredRunRate)}</div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Target</div>
              <div className="metric-value">
                {match.target !== null && match.target !== undefined ? match.target : "—"}
              </div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Innings</div>
              <div className="metric-value">{match.currentInnings ?? (latestBall?.innings || "—")}</div>
            </div>
          </div>
        </div>

        {(match.striker || match.nonStriker || match.bowler) && (
          <div className="match-players-bar">
            {match.striker && (
              <div className="player-mini">
                <div>
                  <div className="player-mini-role">Striker *</div>
                  <div className="player-mini-name">{match.striker.name}</div>
                </div>
                <div className="player-mini-stat">
                  {match.striker.runs ?? 0} ({match.striker.balls ?? 0})
                </div>
              </div>
            )}
            {match.nonStriker && (
              <div className="player-mini">
                <div>
                  <div className="player-mini-role">Non-striker</div>
                  <div className="player-mini-name">{match.nonStriker.name}</div>
                </div>
                <div className="player-mini-stat">
                  {match.nonStriker.runs ?? 0} ({match.nonStriker.balls ?? 0})
                </div>
              </div>
            )}
            {match.bowler && (
              <div className="player-mini">
                <div>
                  <div className="player-mini-role">Bowler</div>
                  <div className="player-mini-name">{match.bowler.name}</div>
                </div>
                <div className="player-mini-stat">
                  {match.bowler.wickets ?? 0}/{match.bowler.runs ?? 0} ({match.bowler.overs ?? "0"})
                </div>
              </div>
            )}
          </div>
        )}

        <div className="scoreboard-strip">
          <div className="text-green" style={{ fontWeight: 500 }}>
            {match.runsNeeded !== null && match.runsNeeded !== undefined && match.ballsRemaining !== null && match.ballsRemaining !== undefined
              ? `Need ${match.runsNeeded} off ${match.ballsRemaining} balls`
              : match.statusText || match.result || (stream.streamError ? `Stream notice: ${stream.streamError}` : "Live updates active")}
          </div>

          {recentBalls.length > 0 && (
            <div className="recent-balls" aria-label="Recent deliveries">
              <span className="recent-label">Recent</span>
              {recentBalls.map((b) => (
                <span key={b.id} className={`ball-chip ${b.kind}`} title={`${b.overLabel}: ${b.commentary}`}>
                  {b.badge}
                </span>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Mobile Unified Tabs */}
      <div className="centre-tabs-mobile" role="tablist" aria-label="Match sections">
        {(
          [
            ["commentary", "Feed", IconActivity],
            ["scorecard", "Scorecard", IconTable],
            ["details", "Details", IconAlert],
            ["predict", "Predict", IconTarget],
            ["leaderboard", "Board", IconTrophy],
            ["chat", "Chat", IconMessage],
            ["ai", "Ask AI", IconSpark],
          ] as const
        ).map(([id, label, Icon]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={mobileTab === id}
            className={`centre-tab-btn${mobileTab === id ? " active" : ""}`}
            onClick={() => setMobileTab(id)}
          >
            <Icon size={14} />
            {label}
          </button>
        ))}
      </div>

      {/* Desktop Split Layout / Mobile Active Tab */}
      <div className="centre-layout">
        {/* Main Column */}
        <div className="panel">
          <div className="centre-desktop-only">
            <div className="tab-bar" role="tablist" aria-label="Primary match view">
              <button
                type="button"
                role="tab"
                aria-selected={mainTab === "commentary"}
                className={`tab-btn${mainTab === "commentary" ? " active" : ""}`}
                onClick={() => setMainTab("commentary")}
              >
                <IconActivity size={14} />
                Commentary
                <span className="mono text-muted text-xs">({stream.balls.length})</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mainTab === "scorecard"}
                className={`tab-btn${mainTab === "scorecard" ? " active" : ""}`}
                onClick={() => setMainTab("scorecard")}
              >
                <IconTable size={14} />
                Scorecard
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mainTab === "details"}
                className={`tab-btn${mainTab === "details" ? " active" : ""}`}
                onClick={() => setMainTab("details")}
              >
                Details
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mainTab === "ai"}
                className={`tab-btn${mainTab === "ai" ? " active" : ""}`}
                onClick={() => setMainTab("ai")}
              >
                <IconSpark size={14} />
                Ask Match AI
              </button>
            </div>
          </div>

          {/* Desktop panel content */}
          <div className="centre-desktop-only">
            {mainTab === "commentary" && (
              <BallFeed
                balls={stream.balls}
                loading={stream.loadingHistory}
                error={stream.historyError}
                lastSeq={stream.lastSeq}
                onRefresh={stream.refreshHistory}
              />
            )}
            {mainTab === "scorecard" && (
              <Scorecard
                match={match}
                innings={inningsList}
                balls={stream.balls}
                loading={stream.loadingHistory}
              />
            )}
            {mainTab === "details" && (
              <div className="details-grid">
                <div className="detail-cell"><div className="detail-label">Match</div><div className="detail-value">{match.title}</div></div>
                <div className="detail-cell"><div className="detail-label">Match ID</div><div className="detail-value mono">{match.id}</div></div>
                <div className="detail-cell"><div className="detail-label">Series</div><div className="detail-value">{match.series || "—"}</div></div>
                <div className="detail-cell"><div className="detail-label">Format</div><div className="detail-value">{match.format || "—"}</div></div>
                <div className="detail-cell"><div className="detail-label">Venue</div><div className="detail-value">{match.venue || "—"}</div></div>
                <div className="detail-cell"><div className="detail-label">Start Time</div><div className="detail-value">{match.startTime ? formatDateTime(match.startTime) : "—"}</div></div>
                <div className="detail-cell"><div className="detail-label">Toss</div><div className="detail-value">{match.toss || "—"}</div></div>
                <div className="detail-cell"><div className="detail-label">Result / Status</div><div className="detail-value">{match.result || match.statusText || matchStatusLabel(match.status)}</div></div>
                <div className="detail-cell"><div className="detail-label">Stream Status</div><div className="detail-value mono">{streamStatusLabel(stream.streamStatus, stream.reconnectAttempt)}</div></div>
                <div className="detail-cell"><div className="detail-label">Last Sequence</div><div className="detail-value mono">#{stream.lastSeq}</div></div>
              </div>
            )}
            {mainTab === "ai" && (
              <AskMatchAIPanel matchId={match.id} matchTitle={match.title} tall />
            )}
          </div>

          {/* Mobile panel content */}
          <div className="centre-mobile-only" style={{ display: "block" }}>
            <style>{`@media (min-width: 1024px) { .centre-mobile-only { display: none !important; } }`}</style>
            {mobileTab === "commentary" && (
              <BallFeed
                balls={stream.balls}
                loading={stream.loadingHistory}
                error={stream.historyError}
                lastSeq={stream.lastSeq}
                onRefresh={stream.refreshHistory}
              />
            )}
            {mobileTab === "scorecard" && (
              <Scorecard
                match={match}
                innings={inningsList}
                balls={stream.balls}
                loading={stream.loadingHistory}
              />
            )}
            {mobileTab === "details" && (
              <div className="details-grid">
                <div className="detail-cell"><div className="detail-label">Match</div><div className="detail-value">{match.title}</div></div>
                <div className="detail-cell"><div className="detail-label">Series</div><div className="detail-value">{match.series || "—"}</div></div>
                <div className="detail-cell"><div className="detail-label">Format</div><div className="detail-value">{match.format || "—"}</div></div>
                <div className="detail-cell"><div className="detail-label">Venue</div><div className="detail-value">{match.venue || "—"}</div></div>
                <div className="detail-cell"><div className="detail-label">Toss</div><div className="detail-value">{match.toss || "—"}</div></div>
                <div className="detail-cell"><div className="detail-label">Result / Status</div><div className="detail-value">{match.result || match.statusText || matchStatusLabel(match.status)}</div></div>
                <div className="detail-cell"><div className="detail-label">Stream Status</div><div className="detail-value mono">{streamStatusLabel(stream.streamStatus, stream.reconnectAttempt)}</div></div>
                <div className="detail-cell"><div className="detail-label">Last Sequence</div><div className="detail-value mono">#{stream.lastSeq}</div></div>
              </div>
            )}
            {mobileTab === "predict" && (
              <PredictionPanel
                match={match}
                balls={stream.balls}
                livePredictions={stream.livePredictions}
                onSubmitted={() => setLbRefresh((n) => n + 1)}
              />
            )}
            {mobileTab === "leaderboard" && (
              <LeaderboardPanel
                matchId={match.id}
                liveEntries={stream.liveLeaderboard}
                refreshSignal={lbRefresh}
              />
            )}
            {mobileTab === "chat" && (
              <FanChatPanel
                matchId={match.id}
                liveMessages={stream.liveChat}
                streamStatus={stream.streamStatus}
              />
            )}
            {mobileTab === "ai" && (
              <AskMatchAIPanel matchId={match.id} matchTitle={match.title} />
            )}
          </div>
        </div>

        {/* Desktop Side Rail */}
        <aside className="centre-rail centre-desktop-only">
          <div className="panel">
            <div className="tab-bar" role="tablist" aria-label="Fan engagement">
              <button
                type="button"
                role="tab"
                aria-selected={railTab === "predict"}
                className={`tab-btn${railTab === "predict" ? " active" : ""}`}
                onClick={() => setRailTab("predict")}
              >
                <IconTarget size={14} />
                Predict
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={railTab === "leaderboard"}
                className={`tab-btn${railTab === "leaderboard" ? " active" : ""}`}
                onClick={() => setRailTab("leaderboard")}
              >
                <IconTrophy size={14} />
                Leaderboard
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={railTab === "chat"}
                className={`tab-btn${railTab === "chat" ? " active" : ""}`}
                onClick={() => setRailTab("chat")}
              >
                <IconMessage size={14} />
                Chat
              </button>
            </div>

            {railTab === "predict" && (
              <PredictionPanel
                match={match}
                balls={stream.balls}
                livePredictions={stream.livePredictions}
                onSubmitted={() => setLbRefresh((n) => n + 1)}
              />
            )}
            {railTab === "leaderboard" && (
              <LeaderboardPanel
                matchId={match.id}
                liveEntries={stream.liveLeaderboard}
                refreshSignal={lbRefresh}
              />
            )}
            {railTab === "chat" && (
              <FanChatPanel
                matchId={match.id}
                liveMessages={stream.liveChat}
                streamStatus={stream.streamStatus}
                tall
              />
            )}
          </div>
        </aside>
      </div>
    </div>
  );
};
