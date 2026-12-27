import React, { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, submitPrediction } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { BallEvent, MatchSummary, PredictionBucket, PredictionRecord } from "../types/krikbuzz";
import { IconAlert, IconCheck, IconLock, IconTarget } from "./Icons";

interface PredictionPanelProps {
  match: MatchSummary;
  balls: BallEvent[];
  livePredictions?: PredictionRecord[];
  onSubmitted?: () => void;
}

const BUCKETS: { value: PredictionBucket; label: string; hint: string }[] = [
  { value: "0-5", label: "0–5", hint: "Tight over" },
  { value: "6-10", label: "6–10", hint: "Steady" },
  { value: "11+", label: "11+", hint: "Big over" },
];

function storageKey(matchId: string, userId: string): string {
  return `krikbuzz_preds_${matchId}_${userId}`;
}

export const PredictionPanel: React.FC<PredictionPanelProps> = ({
  match,
  balls,
  livePredictions = [],
  onSubmitted,
}) => {
  const { isAuthenticated, user } = useAuth();
  const [selectedBucket, setSelectedBucket] = useState<PredictionBucket | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [history, setHistory] = useState<PredictionRecord[]>([]);
  const [lockedOvers, setLockedOvers] = useState<Set<number>>(new Set());

  const currentInnings =
    match.currentInnings ??
    (match.innings.length > 0 ? match.innings[match.innings.length - 1].number : 1);

  // Derive target upcoming over from persisted ball state (1-indexed).
  // `over` is 0-based, so once the current innings has any delivery the next
  // open prediction target is `latest.over + 2`; if a new innings has not
  // started yet, predictions open at Over 1.
  const nextOver = useMemo(() => {
    if (balls.length > 0) {
      const currentBalls = balls.filter((b) => b.innings === currentInnings);
      if (currentBalls.length > 0) {
        const latest = currentBalls[currentBalls.length - 1];
        return latest.over + 2;
      }
      return 1;
    }
    if (match.overs) {
      const [wholeRaw, ballsRaw = "0"] = match.overs.split(".");
      const whole = parseInt(wholeRaw, 10);
      const ballsBowled = parseInt(ballsRaw, 10);
      if (Number.isFinite(whole)) {
        return whole + (Number.isFinite(ballsBowled) && ballsBowled > 0 ? 2 : 1);
      }
    }
    return 1;
  }, [balls, currentInnings, match.overs]);

  const [targetOver, setTargetOver] = useState<number>(nextOver);
  const prevInningsRef = useRef<number>(currentInnings);
  const prevStartTimeRef = useRef<string | undefined>(match.startTime);

  useEffect(() => {
    const inningsChanged = prevInningsRef.current !== currentInnings;
    const matchRestarted =
      Boolean(match.startTime) &&
      Boolean(prevStartTimeRef.current) &&
      prevStartTimeRef.current !== match.startTime;
    prevInningsRef.current = currentInnings;
    if (match.startTime) prevStartTimeRef.current = match.startTime;

    if (matchRestarted) {
      setHistory([]);
      if (user?.id) localStorage.removeItem(storageKey(match.id, user.id));
    }
    if (inningsChanged || matchRestarted) {
      setLockedOvers(new Set());
      setError(null);
      setSuccessMsg(null);
      setTargetOver(nextOver);
      return;
    }
    setTargetOver((cur) => (cur < nextOver ? nextOver : cur));
  }, [nextOver, currentInnings, match.startTime]);

  // Load current user's submitted prediction history for this match
  useEffect(() => {
    if (!user?.id) {
      setHistory([]);
      return;
    }
    try {
      const raw = localStorage.getItem(storageKey(match.id, user.id));
      if (raw) {
        const parsed = JSON.parse(raw) as unknown;
        if (Array.isArray(parsed)) {
          setHistory(parsed as PredictionRecord[]);
        } else if (parsed && typeof parsed === "object") {
          const rec = parsed as { startTime?: string; items?: PredictionRecord[] };
          if (match.startTime && rec.startTime && rec.startTime !== match.startTime) {
            localStorage.removeItem(storageKey(match.id, user.id));
            setHistory([]);
          } else {
            setHistory(Array.isArray(rec.items) ? rec.items : []);
          }
        }
      } else {
        setHistory([]);
      }
    } catch {
      setHistory([]);
    }
  }, [match.id, match.startTime, user?.id]);

  // Merge live WebSocket prediction updates (lock/scored)
  useEffect(() => {
    if (livePredictions.length === 0) return;
    setHistory((prev) => {
      const byOver = new Map<number, PredictionRecord>();
      for (const p of prev) byOver.set(p.over, p);
      let changed = false;
      for (const incoming of livePredictions) {
        if (byOver.has(incoming.over)) {
          byOver.set(incoming.over, { ...byOver.get(incoming.over)!, ...incoming });
          changed = true;
        }
      }
      if (!changed) return prev;
      const next = Array.from(byOver.values()).sort((a, b) => b.over - a.over);
      if (user?.id) {
        localStorage.setItem(
          storageKey(match.id, user.id),
          JSON.stringify({ startTime: match.startTime, items: next })
        );
      }
      return next;
    });
  }, [livePredictions, match.id, match.startTime, user?.id]);

  const existingForOver = useMemo(
    () => history.find((h) => h.over === targetOver) || null,
    [history, targetOver]
  );

  const isLocked =
    match.status === "completed" ||
    targetOver < nextOver ||
    lockedOvers.has(targetOver) ||
    existingForOver?.status === "locked" ||
    existingForOver?.status === "scored";

  const totalPoints = useMemo(
    () => history.reduce((sum, h) => sum + (h.pointsEarned ?? 0), 0),
    [history]
  );

  const handleSubmit = async () => {
    if (!selectedBucket) return;
    setSubmitting(true);
    setError(null);
    setSuccessMsg(null);

    try {
      const record = await submitPrediction(match.id, {
        over: targetOver,
        bucket: selectedBucket,
      });
      setHistory((prev) => {
        const next = [record, ...prev.filter((p) => p.over !== record.over)].sort(
          (a, b) => b.over - a.over
        );
        if (user?.id) {
          localStorage.setItem(
            storageKey(match.id, user.id),
            JSON.stringify({ startTime: match.startTime, items: next })
          );
        }
        return next;
      });
      setSuccessMsg(
        record.message || `Prediction saved for Over ${record.over}: ${record.bucket} runs.`
      );
      setSelectedBucket(null);
      onSubmitted?.();
    } catch (err) {
      if (err instanceof ApiError && (err.status === 409 || /lock|closed|already/i.test(err.message))) {
        setLockedOvers((prev) => new Set(prev).add(targetOver));
        setError(`Over ${targetOver} closed: ${err.message}`);
      } else if (err instanceof ApiError && err.status === 401) {
        setError("Session expired or unauthorized. Please sign in to submit over predictions.");
      } else {
        setError(err instanceof Error ? err.message : "Failed to submit prediction.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  const stateBadge = existingForOver
    ? existingForOver.status
    : isLocked
      ? "locked"
      : "open";

  return (
    <div className="panel-body stack-md">
      <div className="row-between">
        <div className="row-wrap" style={{ gap: 6 }}>
          <IconTarget size={15} className="text-green" />
          <strong style={{ fontSize: 13 }}>Over {targetOver} Runs</strong>
        </div>
        <span
          className={`badge ${
            stateBadge === "scored"
              ? "badge-green"
              : stateBadge === "locked"
                ? "badge-paused"
                : "badge-upcoming"
          }`}
        >
          {stateBadge === "locked" && <IconLock size={11} />}
          {stateBadge}
        </span>
      </div>

      {!isAuthenticated ? (
        <div className="alert">
          <IconLock size={15} />
          <div className="alert-content">
            <Link to="/login" className="text-green" style={{ fontWeight: 600 }}>
              Sign in
            </Link>{" "}
            to lock in predictions before each over and climb the leaderboard.
          </div>
        </div>
      ) : (
        <>
          <div className="row-between">
            <label htmlFor="pred-over-input" className="text-xs text-secondary">
              Target over (before bowling starts)
            </label>
            <input
              id="pred-over-input"
              type="number"
              min={1}
              max={50}
              className="input mono"
              style={{ width: 78, padding: "5px 8px", textAlign: "center" }}
              value={targetOver}
              onChange={(e) => {
                const v = parseInt(e.target.value, 10);
                if (Number.isFinite(v) && v >= 1) {
                  setTargetOver(v);
                  setError(null);
                  setSuccessMsg(null);
                }
              }}
              disabled={match.status === "completed"}
            />
          </div>

          <div className="bucket-grid" role="radiogroup" aria-label={`Runs bucket for over ${targetOver}`}>
            {BUCKETS.map((b) => {
              const isSelected =
                selectedBucket === b.value ||
                (!selectedBucket && existingForOver?.bucket === b.value);
              return (
                <button
                  key={b.value}
                  type="button"
                  role="radio"
                  aria-checked={isSelected}
                  className={`bucket-btn${isSelected ? " selected" : ""}`}
                  disabled={isLocked || submitting}
                  onClick={() => {
                    setSelectedBucket(b.value);
                    setError(null);
                  }}
                >
                  <span className="bucket-range">{b.label}</span>
                  <span className="bucket-sub">{b.hint}</span>
                </button>
              );
            })}
          </div>

          {existingForOver && (
            <div className="alert alert-success">
              <IconCheck size={15} />
              <div className="alert-content">
                Your pick for Over {existingForOver.over}:{" "}
                <strong className="mono">{existingForOver.bucket}</strong>
                {existingForOver.pointsEarned !== null && existingForOver.pointsEarned !== undefined
                  ? ` · ${existingForOver.pointsEarned} pts`
                  : ""}
              </div>
            </div>
          )}

          {error && (
            <div className="alert alert-error" role="alert">
              <IconAlert size={15} />
              <div className="alert-content">{error}</div>
            </div>
          )}

          {successMsg && !error && (
            <div className="alert alert-success" role="status">
              <IconCheck size={15} />
              <div className="alert-content">{successMsg}</div>
            </div>
          )}

          <button
            type="button"
            className="btn btn-primary btn-block"
            disabled={!selectedBucket || isLocked || submitting}
            onClick={handleSubmit}
          >
            {submitting
              ? "Submitting…"
              : isLocked
                ? match.status === "completed"
                  ? "Match completed"
                  : `Over ${targetOver} locked`
                : selectedBucket
                  ? `Lock ${selectedBucket} for Over ${targetOver}`
                  : "Select a runs bucket"}
          </button>
        </>
      )}

      {/* History */}
      <div style={{ borderTop: "1px solid var(--border-subtle)", paddingTop: 12 }}>
        <div className="row-between" style={{ marginBottom: 8 }}>
          <span className="text-xs text-secondary" style={{ fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.04em" }}>
            Your history
          </span>
          {history.length > 0 && (
            <span className="mono text-xs text-green">
              {totalPoints} pts recorded
            </span>
          )}
        </div>

        {history.length === 0 ? (
          <p className="text-xs text-muted" style={{ margin: 0 }}>
            No predictions submitted in this session for this match yet.
          </p>
        ) : (
          <div className="prediction-list">
            {history.map((item) => (
              <div key={item.id} className="prediction-item">
                <div>
                  <strong className="mono">Ov {item.over}</strong>
                  <span className="text-secondary"> · {item.bucket} runs</span>
                </div>
                <div className="row-wrap" style={{ gap: 6 }}>
                  {item.pointsEarned !== null && item.pointsEarned !== undefined && (
                    <span className="mono text-xs text-green">+{item.pointsEarned}</span>
                  )}
                  <span
                    className={`badge ${
                      item.status === "scored"
                        ? "badge-green"
                        : item.status === "locked"
                          ? "badge-paused"
                          : "badge-upcoming"
                    }`}
                  >
                    {item.status}
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
