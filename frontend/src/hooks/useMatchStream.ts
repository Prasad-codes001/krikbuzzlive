import { useCallback, useEffect, useRef, useState } from "react";
import { getWsUrl } from "../config/env";
import { fetchMatchBalls, fetchMatchChat } from "../api/client";
import {
  mergeSortedBalls,
  normalizeBall,
  normalizeChatMessage,
  normalizeInnings,
  normalizeLeaderboard,
  normalizeMatch,
  normalizePredictionRecord,
} from "../api/normalizers";
import {
  AuthUser,
  BallEvent,
  ChatMessage,
  InningsSummary,
  LeaderboardEntry,
  MatchSummary,
  PredictionRecord,
  StreamStatus,
} from "../types/krikbuzz";

interface CachedMatchSnapshot {
  match: MatchSummary | null;
  balls: BallEvent[];
  innings: InningsSummary[] | null;
}

function readCachedMatch(matchId: string): CachedMatchSnapshot | null {
  try {
    const raw = localStorage.getItem(`krikbuzz_match_${matchId}`);
    if (!raw) return null;
    const value = JSON.parse(raw) as Record<string, unknown>;
    const match = normalizeMatch(value.match);
    if (match && match.id !== matchId) return null;
    const balls = Array.isArray(value.balls)
      ? value.balls
          .map((ball) => normalizeBall(ball, matchId))
          .filter((ball): ball is BallEvent => Boolean(ball))
      : [];
    const innings = Array.isArray(value.innings)
      ? value.innings
          .map((item, index) => normalizeInnings(item, index + 1))
          .filter((item): item is InningsSummary => Boolean(item))
      : null;
    return { match, balls, innings };
  } catch {
    return null;
  }
}

interface UseMatchStreamOptions {
  matchId: string;
  initialSeq?: number;
  currentUser?: AuthUser | null;
  enabled?: boolean;
}

export interface MatchStreamState {
  balls: BallEvent[];
  liveMatch: MatchSummary | null;
  liveInnings: InningsSummary[] | null;
  liveChat: ChatMessage[];
  liveLeaderboard: LeaderboardEntry[] | null;
  livePredictions: PredictionRecord[];
  streamStatus: StreamStatus;
  streamError: string | null;
  lastSeq: number;
  lastEventAt: string | null;
  reconnectAttempt: number;
  loadingHistory: boolean;
  historyError: string | null;
  refreshHistory: () => Promise<void>;
  reconnectNow: () => void;
}

export function useMatchStream({
  matchId,
  initialSeq = 0,
  currentUser,
  enabled = true,
}: UseMatchStreamOptions): MatchStreamState {
  const [balls, setBalls] = useState<BallEvent[]>([]);
  const [liveMatch, setLiveMatch] = useState<MatchSummary | null>(null);
  const [liveInnings, setLiveInnings] = useState<InningsSummary[] | null>(null);
  const [liveChat, setLiveChat] = useState<ChatMessage[]>([]);
  const [liveLeaderboard, setLiveLeaderboard] = useState<LeaderboardEntry[] | null>(null);
  const [livePredictions, setLivePredictions] = useState<PredictionRecord[]>([]);
  const [streamStatus, setStreamStatus] = useState<StreamStatus>("idle");
  const [streamError, setStreamError] = useState<string | null>(null);
  const [lastSeq, setLastSeq] = useState<number>(initialSeq);
  const [lastEventAt, setLastEventAt] = useState<string | null>(null);
  const [reconnectAttempt, setReconnectAttempt] = useState<number>(0);
  const [loadingHistory, setLoadingHistory] = useState<boolean>(true);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const lastSeqRef = useRef<number>(initialSeq);
  const liveMatchSeqRef = useRef<number>(-1);
  const wsRef = useRef<WebSocket | null>(null);
  const retryTimerRef = useRef<number | null>(null);
  const syncTimerRef = useRef<number | null>(null);
  const attemptRef = useRef<number>(0);
  const unmountedRef = useRef<boolean>(false);
  const currentUserRef = useRef(currentUser);
  currentUserRef.current = currentUser;

  const cancelPendingSync = useCallback(() => {
    if (syncTimerRef.current !== null) {
      window.clearTimeout(syncTimerRef.current);
      syncTimerRef.current = null;
    }
  }, []);

  // Authoritative monotonic update for liveMatch + liveInnings together.
  // Rejects stale snapshots whose lastSeq is strictly lower than what we have
  // already applied (prevents slow HTTP polls or duplicate WS frames from
  // reverting the scoreboard).
  const applyLiveMatch = useCallback(
    (
      nextMatch: MatchSummary | null | undefined,
      inningsOverride?: InningsSummary[] | null,
      options?: { force?: boolean; fallbackSeq?: number }
    ): boolean => {
      if (!nextMatch) return false;
      const incomingSeq = Math.max(nextMatch.lastSeq ?? 0, options?.fallbackSeq ?? 0);
      const isForce = Boolean(options?.force);

      if (!isForce && liveMatchSeqRef.current >= 0 && incomingSeq < liveMatchSeqRef.current) {
        return false;
      }

      if (incomingSeq > liveMatchSeqRef.current) {
        liveMatchSeqRef.current = incomingSeq;
      }
      if (incomingSeq > lastSeqRef.current) {
        lastSeqRef.current = incomingSeq;
        setLastSeq(incomingSeq);
      }

      const normalizedNext: MatchSummary =
        nextMatch.lastSeq >= incomingSeq ? nextMatch : { ...nextMatch, lastSeq: incomingSeq };

      setLiveMatch(normalizedNext);
      if (inningsOverride && inningsOverride.length > 0) {
        setLiveInnings(inningsOverride);
      } else if (normalizedNext.innings.length > 0) {
        setLiveInnings(normalizedNext.innings);
      }
      cancelPendingSync();
      return true;
    },
    [cancelPendingSync]
  );

  // Project immediate ball totals onto liveMatch ONLY when a ball arrives
  // without an accompanying match snapshot (e.g., replay/commentary/slim frame)
  // and its seq is strictly newer than the last applied authoritative snapshot.
  const projectBallOntoLiveMatch = useCallback((ball: BallEvent) => {
    if (ball.seq <= liveMatchSeqRef.current) return;
    setLiveMatch((prev) => {
      if (!prev) return prev;
      if (ball.seq <= (prev.lastSeq ?? 0)) return prev;
      const hasTotals =
        ball.totalRuns !== undefined &&
        ball.totalRuns !== null &&
        ball.totalWickets !== undefined &&
        ball.totalWickets !== null;
      if (!hasTotals) return prev;
      const totalRuns = ball.totalRuns!;
      const totalWickets = ball.totalWickets!;
      return {
        ...prev,
        currentInnings: ball.innings,
        runs: totalRuns,
        wickets: totalWickets,
        scoreText: ball.scoreLabel || `${totalRuns}/${totalWickets}`,
        lastSeq: ball.seq,
      };
    });
  }, []);

  const commitBalls = useCallback((incoming: BallEvent[]) => {
    if (incoming.length === 0) return;
    setBalls((prev) => {
      // If innings moved backwards (e.g. demo match restarted from Innings 2 to Innings 1),
      // discard the stale balls from the previous match cycle.
      const prevMaxInnings = prev.reduce((max, b) => Math.max(max, b.innings), 0);
      const minIncomingInnings = incoming.reduce((min, b) => Math.min(min, b.innings), Infinity);
      const base = minIncomingInnings < prevMaxInnings ? [] : prev;
      const merged = mergeSortedBalls(base, incoming);
      const maxSeq = merged.length > 0 ? merged[merged.length - 1].seq : lastSeqRef.current;
      if (maxSeq > lastSeqRef.current) {
        lastSeqRef.current = maxSeq;
        setLastSeq(maxSeq);
      }
      return merged;
    });
    setLastEventAt(new Date().toISOString());
  }, []);

  const applyFullHistory = useCallback((serverBalls: BallEvent[], serverMatch?: MatchSummary | null) => {
    const serverLastSeq = serverMatch?.lastSeq ?? 0;
    const maxServerBallSeq = serverBalls.length > 0 ? serverBalls[serverBalls.length - 1].seq : 0;
    const authoritativeCutoff = Math.max(serverLastSeq, maxServerBallSeq);

    setBalls((prev) => {
      // Keep only live WS balls strictly newer than the authoritative snapshot
      // so stale/deleted balls from a previous match cycle never linger.
      const newerLive = prev.filter((b) => b.seq > authoritativeCutoff);
      return mergeSortedBalls(serverBalls, newerLive);
    });

    if (authoritativeCutoff > lastSeqRef.current) {
      lastSeqRef.current = authoritativeCutoff;
      setLastSeq(authoritativeCutoff);
    }
    if (serverBalls.length > 0) {
      setLastEventAt(new Date().toISOString());
    }
  }, []);

  const mergeChat = useCallback((incoming: ChatMessage[]) => {
    if (incoming.length === 0) return;
    setLiveChat((prev) => {
      const map = new Map<string, ChatMessage>();
      for (const msg of [...prev, ...incoming]) map.set(msg.id, msg);
      return Array.from(map.values())
        .sort((a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime())
        .slice(-200);
    });
  }, []);

  useEffect(() => {
    if (!matchId || (!liveMatch && balls.length === 0)) return;
    if (liveMatch && liveMatch.id !== matchId) return;
    try {
      localStorage.setItem(
        `krikbuzz_match_${matchId}`,
        JSON.stringify({
          match: liveMatch,
          innings: liveInnings,
          balls: balls.slice(-500),
        })
      );
    } catch {
      // Offline persistence is best-effort when browser storage is unavailable.
    }
  }, [matchId, liveMatch, liveInnings, balls]);

  const refreshHistory = useCallback(async () => {
    if (!matchId || !enabled) return;
    setLoadingHistory(true);
    setHistoryError(null);
    try {
      const data = await fetchMatchBalls(matchId, lastSeqRef.current);
      if (unmountedRef.current) return;
      const isResetSnapshot = Boolean(
        data.match &&
        data.match.status === "live" &&
        data.match.currentInnings === 1 &&
        (data.match.runs ?? 0) === 0 &&
        (data.match.wickets ?? 0) === 0 &&
        (!data.match.overs || data.match.overs === "0.0")
      );
      if (isResetSnapshot) {
        const full = await fetchMatchBalls(matchId, 0);
        if (unmountedRef.current) return;
        applyFullHistory(full.balls, full.match);
        applyLiveMatch(full.match, full.innings, { force: true });
        return;
      }
      if (data.balls.length > 0) commitBalls(data.balls);
      applyLiveMatch(data.match, data.innings);
    } catch (err) {
      if (unmountedRef.current) return;
      setHistoryError(err instanceof Error ? err.message : "Failed to load ball-by-ball feed");
    } finally {
      if (!unmountedRef.current) setLoadingHistory(false);
    }
  }, [matchId, enabled, commitBalls, applyFullHistory, applyLiveMatch]);

  const scheduleAuthoritativeSync = useCallback(() => {
    if (syncTimerRef.current !== null || unmountedRef.current) return;
    syncTimerRef.current = window.setTimeout(() => {
      syncTimerRef.current = null;
      if (!unmountedRef.current) {
        void refreshHistory();
      }
    }, 200);
  }, [refreshHistory]);

  const handleWsPayload = useCallback(
    (rawData: string) => {
      let parsed: unknown;
      try {
        parsed = JSON.parse(rawData);
      } catch {
        return;
      }

      if (Array.isArray(parsed)) {
        const list = parsed
          .map((item) => normalizeBall(item, matchId))
          .filter((x): x is BallEvent => Boolean(x));
        if (list.length > 0) commitBalls(list);
        return;
      }

      if (!parsed || typeof parsed !== "object") return;
      const msg = parsed as Record<string, unknown>;
      const type = String(msg.type || msg.event || "").toLowerCase();

      if (type === "ping" || type === "pong" || type === "heartbeat") return;

      if (type === "error") {
        setStreamError(typeof msg.message === "string" ? msg.message : "WebSocket stream error");
        return;
      }

      if (type === "chat" || type === "chat_message") {
        const chatMsg = normalizeChatMessage(msg.data ?? msg.message ?? msg.chat ?? msg, currentUserRef.current);
        if (chatMsg) mergeChat([chatMsg]);
        return;
      }

      if (type === "leaderboard" || type === "leaderboard_update") {
        setLiveLeaderboard(normalizeLeaderboard(msg.data ?? msg.leaderboard ?? msg, currentUserRef.current));
        return;
      }

      if (type === "prediction" || type === "prediction_update" || type === "prediction_scored") {
        const rec = normalizePredictionRecord(msg.data ?? msg.prediction ?? msg, 0, "0-5");
        if (rec.over > 0) {
          setLivePredictions((prev) => [rec, ...prev.filter((p) => p.over !== rec.over)]);
        }
        return;
      }

      if (type === "innings_summary") {
        const summaryNumber = Number(msg.innings);
        const highlights = Array.isArray(msg.highlights)
          ? msg.highlights.filter((item): item is string => typeof item === "string").slice(0, 3)
          : [];
        if (msg.matchId === matchId && Number.isInteger(summaryNumber) && highlights.length === 3) {
          const team = typeof msg.team === "string" ? msg.team : `Innings ${summaryNumber}`;
          setLiveInnings((previous) => {
            const current = previous || [];
            const index = current.findIndex((innings) => innings.number === summaryNumber);
            if (index < 0) {
              return [
                ...current,
                { number: summaryNumber, team, runs: null, wickets: null, overs: null, highlights },
              ].sort((a, b) => a.number - b.number);
            }
            return current.map((innings, itemIndex) =>
              itemIndex === index ? { ...innings, highlights } : innings
            );
          });
          void refreshHistory();
        }
        return;
      }

      if (type === "match" || type === "match_update" || type === "snapshot") {
        const matchCandidate = msg.match ?? msg.data ?? msg;
        const m = normalizeMatch(matchCandidate);
        const rawInnings = Array.isArray(msg.innings)
          ? msg.innings
          : msg.scorecard && typeof msg.scorecard === "object" && Array.isArray((msg.scorecard as Record<string, unknown>).innings)
            ? ((msg.scorecard as Record<string, unknown>).innings as unknown[])
            : null;
        const parsedInnings = rawInnings
          ? rawInnings.map((i, idx) => normalizeInnings(i, idx + 1)).filter((x): x is InningsSummary => Boolean(x))
          : null;
        if (m) {
          const isFreshReset =
            m.status === "live" &&
            m.currentInnings === 1 &&
            (m.runs ?? 0) === 0 &&
            (m.wickets ?? 0) === 0 &&
            (!m.overs || m.overs === "0.0") &&
            !Array.isArray(msg.balls);
          const applied = applyLiveMatch(m, parsedInnings, { force: isFreshReset });
          if (applied && isFreshReset) {
            const cutoff = m.lastSeq ?? lastSeqRef.current;
            setBalls((prev) => prev.filter((b) => b.seq > cutoff));
            setLivePredictions([]);
          }
        } else if (parsedInnings) {
          setLiveInnings(parsedInnings);
        }
        if (Array.isArray(msg.balls)) {
          const list = msg.balls.map((b) => normalizeBall(b, matchId)).filter((x): x is BallEvent => Boolean(x));
          if (list.length > 0) commitBalls(list);
        }
        return;
      }

      if (type === "commentary") {
        const ball = normalizeBall(msg.ball ?? msg.data ?? msg, matchId);
        if (ball) {
          commitBalls([ball]);
          if (ball.seq > liveMatchSeqRef.current) {
            projectBallOntoLiveMatch(ball);
            scheduleAuthoritativeSync();
          }
        }
        return;
      }

      if (type === "replay" || Array.isArray(msg.balls) || Array.isArray(msg.events)) {
        const arr = Array.isArray(msg.balls) ? msg.balls : Array.isArray(msg.events) ? msg.events : [];
        const list = arr.map((b) => normalizeBall(b, matchId)).filter((x): x is BallEvent => Boolean(x));
        if (list.length > 0) {
          commitBalls(list);
          const latest = list[list.length - 1];
          if (latest.seq > liveMatchSeqRef.current) {
            projectBallOntoLiveMatch(latest);
            scheduleAuthoritativeSync();
          }
        }
        return;
      }

      // Single ball event envelope or flat object
      const candidate = msg.ball ?? msg.data ?? msg;
      const ball = normalizeBall(candidate, matchId);
      const envelopeMatch = msg.match ? normalizeMatch(msg.match) : null;
      if (ball) {
        commitBalls([ball]);
      }
      if (envelopeMatch) {
        applyLiveMatch(envelopeMatch, null, { fallbackSeq: ball?.seq });
      } else if (ball && ball.seq > liveMatchSeqRef.current) {
        projectBallOntoLiveMatch(ball);
        scheduleAuthoritativeSync();
      }
    },
    [
      matchId,
      commitBalls,
      mergeChat,
      refreshHistory,
      applyLiveMatch,
      projectBallOntoLiveMatch,
      scheduleAuthoritativeSync,
    ]
  );

  const connectWs = useCallback(() => {
    if (!matchId || !enabled || unmountedRef.current) return;
    if (retryTimerRef.current) {
      window.clearTimeout(retryTimerRef.current);
      retryTimerRef.current = null;
    }
    if (wsRef.current) {
      wsRef.current.onclose = null;
      wsRef.current.onerror = null;
      wsRef.current.close();
      wsRef.current = null;
    }

    const url = getWsUrl(matchId, lastSeqRef.current);
    setStreamStatus(attemptRef.current > 0 ? "reconnecting" : "connecting");
    setStreamError(null);

    try {
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        if (unmountedRef.current) {
          ws.close();
          return;
        }
        attemptRef.current = 0;
        setReconnectAttempt(0);
        setStreamStatus("live");
        setStreamError(null);
        // Fetch persisted chat on first connect and every reconnect so devices
        // that were offline/reloading catch up on messages missed while away.
        fetchMatchChat(matchId, currentUserRef.current)
          .then((messages) => {
            if (!unmountedRef.current && wsRef.current === ws) mergeChat(messages);
          })
          .catch(() => {
            // Chat history is best-effort; live socket and scoring still work.
          });
      };

      ws.onmessage = (event) => {
        if (unmountedRef.current) return;
        if (typeof event.data === "string") {
          handleWsPayload(event.data);
        }
      };

      ws.onerror = () => {
        if (unmountedRef.current) return;
        setStreamError("Live socket interrupted");
      };

      ws.onclose = () => {
        if (unmountedRef.current) return;
        attemptRef.current += 1;
        setReconnectAttempt(attemptRef.current);
        const delayMs = Math.min(15000, 1000 * Math.pow(2, Math.min(attemptRef.current - 1, 4)));
        setStreamStatus("reconnecting");
        retryTimerRef.current = window.setTimeout(() => {
          connectWs();
        }, delayMs);
      };
    } catch (err) {
      setStreamStatus("error");
      setStreamError(err instanceof Error ? err.message : "WebSocket connection failed");
    }
  }, [matchId, enabled, handleWsPayload, mergeChat]);

  const reconnectNow = useCallback(() => {
    attemptRef.current = 0;
    setReconnectAttempt(0);
    connectWs();
  }, [connectWs]);

  useEffect(() => {
    const handleOnline = () => {
      void refreshHistory();
      reconnectNow();
    };
    window.addEventListener("online", handleOnline);
    return () => window.removeEventListener("online", handleOnline);
  }, [refreshHistory, reconnectNow]);

  // Reset state cleanly when switching matchId
  useEffect(() => {
    unmountedRef.current = false;
    const cached = readCachedMatch(matchId);
    const cachedSeq = Math.max(
      initialSeq,
      cached?.match?.lastSeq || 0,
      cached?.balls.length ? cached.balls[cached.balls.length - 1].seq : 0
    );
    lastSeqRef.current = cachedSeq;
    liveMatchSeqRef.current = cached?.match?.lastSeq ?? -1;
    cancelPendingSync();
    setBalls(cached?.balls || []);
    setLiveMatch(cached?.match || null);
    setLiveInnings(cached?.innings || null);
    setLiveChat([]);
    setLiveLeaderboard(null);
    setLivePredictions([]);
    setLastSeq(cachedSeq);
    setLastEventAt(null);
    setStreamError(null);
    setHistoryError(null);
    attemptRef.current = 0;
    setReconnectAttempt(0);

    if (!matchId || !enabled) {
      setStreamStatus("disconnected");
      setLoadingHistory(false);
      return;
    }

    // Fetch history first so WS replays only newer seqs
    let cancelled = false;
    setLoadingHistory(true);
    fetchMatchChat(matchId, currentUserRef.current)
      .then((messages) => {
        if (cancelled || unmountedRef.current) return;
        mergeChat(messages);
      })
      .catch(() => {
        // Chat history is best-effort; do not block the live match stream.
      });
    fetchMatchBalls(matchId, 0)
      .then((data) => {
        if (cancelled || unmountedRef.current) return;
        applyFullHistory(data.balls, data.match);
        // Before the WebSocket connects, the initial full fetch is authoritative
        // even if the backend DB was wiped and lastSeq restarted lower than cache.
        applyLiveMatch(data.match, data.innings, {
          force:
            wsRef.current === null ||
            liveMatchSeqRef.current < 0 ||
            Boolean(data.match && data.match.lastSeq >= liveMatchSeqRef.current),
        });
      })
      .catch((err) => {
        if (cancelled || unmountedRef.current) return;
        setHistoryError(err instanceof Error ? err.message : "Unable to load ball history");
      })
      .finally(() => {
        if (cancelled || unmountedRef.current) return;
        setLoadingHistory(false);
        connectWs();
      });

    return () => {
      cancelled = true;
      unmountedRef.current = true;
      cancelPendingSync();
      if (retryTimerRef.current) {
        window.clearTimeout(retryTimerRef.current);
        retryTimerRef.current = null;
      }
      if (wsRef.current) {
        wsRef.current.onclose = null;
        wsRef.current.onerror = null;
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, [matchId, enabled, initialSeq, commitBalls, applyFullHistory, applyLiveMatch, cancelPendingSync, connectWs, mergeChat]);

  return {
    balls,
    liveMatch,
    liveInnings,
    liveChat,
    liveLeaderboard,
    livePredictions,
    streamStatus,
    streamError,
    lastSeq,
    lastEventAt,
    reconnectAttempt,
    loadingHistory,
    historyError,
    refreshHistory,
    reconnectNow,
  };
}
